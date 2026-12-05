"""
GeoSurf 3D Backend — FastAPI + OpenCV + Ollama (Structured JSON Schema) + OpenPyXL

Пайплайн обработки геологических разрезов:
1. POST /api/v1/jobs — принимает изображение разреза, создаёт отдельную задачу и папку.
2. OpenCV — нормализует контраст (CLAHE) и подготавливает изображение для Vision-модели.
3. Ollama (/api/chat) — получает изображение в base64 и строгую JSON Schema (SectionResult).
4. Pydantic — валидирует результат и сохраняет SectionResult в JSON.
5. OpenPyXL — формирует Excel-таблицу (.xlsx) по тому же SectionResult.
6. GET /api/v1/jobs/{job_id} — отдаёт статус и SectionResult для Three.js.

Запуск:
    pip install fastapi uvicorn python-multipart httpx pydantic opencv-python numpy openpyxl
    ollama pull qwen2.5vl:7b
    uvicorn backend_ollama:app --host 0.0.0.0 --port 8000 --reload
"""

import base64
import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Literal, Optional

import cv2
import httpx
import numpy as np
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import BaseModel, Field

# =============================================================================
# 1. CONFIGURATION
# =============================================================================
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5vl:7b")
JOBS_ROOT = Path(os.getenv("GEOSURF_JOBS_DIR", "./jobs_storage"))
JOBS_ROOT.mkdir(parents=True, exist_ok=True)


# =============================================================================
# 2. PYDANTIC CONTRACT (SectionResult JSON Schema)
# =============================================================================
class OreInterval(BaseModel):
    from_depth: float = Field(..., alias="from", description="Глубина кровли рудного интервала, м")
    to_depth: float = Field(..., alias="to", description="Глубина подошвы рудного интервала, м")
    thickness: float = Field(..., description="Мощность рудного интервала, м")
    grade: float = Field(..., description="Содержание урана, %")
    p_val: float = Field(0.0, description="Метропроцент (м%)")

    model_config = {"populate_by_name": True}


class WellData(BaseModel):
    well_id: str = Field(..., description="Номер скважины, например '7321'")
    x_percent: float = Field(..., ge=0.0, le=100.0, description="Положение по профилю слева направо, %")
    z_offset: float = Field(0.25, ge=-1.0, le=1.0, description="Смещение скважины от линии разреза на плане сверху (-1..1)")
    collar_z: float = Field(..., description="Абсолютная отметка устья, м")
    water_z: float = Field(..., description="Абсолютная отметка уровня подземных вод, м")
    total_depth: float = Field(..., gt=0.0, description="Глубина скважины, м")
    ore: Optional[OreInterval] = Field(None, description="Рудный интервал (если вскрыт)")


class SectionResult(BaseModel):
    title: str = Field(..., description="Название геологического разреза")
    scale: str = Field("1:1000", description="Масштаб разреза")
    camera_preset: Literal["iso", "front", "top", "side"] = Field(
        "iso", description="Рекомендуемый начальный ракурс Three.js"
    )
    summary: str = Field("", description="Краткое геологическое описание разреза")
    wells: List[WellData] = Field(..., min_length=1, description="Список скважин на разрезе")


class JobRecord(BaseModel):
    job_id: str
    filename: str
    status: Literal["queued", "opencv_processing", "ollama_analyzing", "generating_xlsx", "completed", "failed"]
    created_at: str
    model: str
    result: Optional[SectionResult] = None
    error: Optional[str] = None


# In-memory registry backed by JSON files on disk
JOBS_DB: Dict[str, JobRecord] = {}


# =============================================================================
# 3. OPENCV PREPROCESSING
# =============================================================================
def preprocess_section_image(image_path: Path, processed_path: Path) -> str:
    """
    Читает изображение через OpenCV, выравнивает контраст (CLAHE) для лучшего чтения
    подписей скважин и масштаба, ограничивает максимальную сторону до 2048px
    и возвращает base64-строку JPG для Ollama.
    """
    img = cv2.imread(str(image_path))
    if img is None:
        raise ValueError("OpenCV не смог прочитать загруженное изображение")

    h, w = img.shape[:2]
    max_side = 2048
    if max(h, w) > max_side:
        scale = max_side / float(max(h, w))
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_ch)
    enhanced = cv2.cvtColor(cv2.merge((l_enhanced, a_ch, b_ch)), cv2.COLOR_LAB2BGR)

    cv2.imwrite(str(processed_path), enhanced, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    ok, buf = cv2.imencode(".jpg", enhanced, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    if not ok:
        raise ValueError("Ошибка кодирования JPG в OpenCV")

    return base64.b64encode(buf.tobytes()).decode("utf-8")


# =============================================================================
# 4. OLLAMA VISION + STRUCTURED JSON SCHEMA CLIENT
# =============================================================================
async def analyze_with_ollama(image_b64: str, model: str = OLLAMA_MODEL) -> SectionResult:
    """
    Отправляет подготовленный JPG и строгую JSON Schema модели SectionResult
    в локальную Ollama (/api/chat) и валидирует ответ через Pydantic.
    """
    schema = SectionResult.model_json_schema(by_alias=True)

    prompt = (
        "Ты — ведущий инженер-геолог. Проанализируй изображение геологического разреза.\n"
        "Извлеки данные по всем скважинам строго слева направо:\n"
        "1. well_id — номер скважины (строка, например '7320').\n"
        "2. x_percent — горизонтальная позиция на разрезе в процентах от 0 до 100.\n"
        "3. z_offset — смещение скважины от линии профиля на плане внизу чертежа (от -1.0 до +1.0).\n"
        "4. collar_z — абсолютная отметка устья скважины в метрах.\n"
        "5. water_z — абсолютная отметка уровня подземных вод (если указана глубина до воды, вычти её из collar_z).\n"
        "6. total_depth — общая глубина скважины в метрах.\n"
        "7. ore — если на разрезе подписан урановый рудный интервал, заполни {from, to, thickness, grade, p_val}, иначе null.\n"
        "Также укажи title, scale, summary и рекомендуемый camera_preset ('iso', 'front', 'top' или 'side').\n"
        "Верни строго валидный JSON, соответствующий переданной JSON Schema."
    )

    payload = {
        "model": model,
        "stream": False,
        "format": schema,
        "options": {"temperature": 0.1},
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [image_b64],
            }
        ],
    }

    async with httpx.AsyncClient(timeout=180.0) as client:
        resp = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
        resp.raise_for_status()
        raw_content = resp.json()["message"]["content"]

    parsed_dict = json.loads(raw_content)
    if "wells" in parsed_dict and isinstance(parsed_dict["wells"], list):
        parsed_dict["wells"].sort(key=lambda w: float(w.get("x_percent", 50)))

    return SectionResult.model_validate(parsed_dict)


# =============================================================================
# 5. EXCEL (.XLSX) REPORT GENERATOR
# =============================================================================
def build_xlsx_from_section(section: SectionResult, xlsx_path: Path) -> None:
    """Формирует структурированный Excel-файл из проверенного SectionResult."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Скважины и руда"

    headers = [
        "Номер скважины",
        "Профиль X (%)",
        "Абс. отметка устья (м)",
        "Абс. отметка УГВ (м)",
        "Глубина до воды (м)",
        "Глубина скважины (м)",
        "Абс. отметка забоя (м)",
        "Руда от (м)",
        "Руда до (м)",
        "Мощность руды (м)",
        "Содержание U (%)",
        "Метропроцент (м%)",
    ]

    header_fill = PatternFill(start_color="0F1D2B", end_color="0F1D2B", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for w in section.wells:
        ws.append([
            w.well_id,
            round(w.x_percent, 1),
            round(w.collar_z, 2),
            round(w.water_z, 2),
            round(w.collar_z - w.water_z, 2),
            round(w.total_depth, 2),
            round(w.collar_z - w.total_depth, 2),
            round(w.ore.from_depth, 2) if w.ore else None,
            round(w.ore.to_depth, 2) if w.ore else None,
            round(w.ore.thickness, 2) if w.ore else None,
            w.ore.grade if w.ore else None,
            w.ore.p_val if w.ore else None,
        ])

    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 28)

    wb.save(str(xlsx_path))


# =============================================================================
# 6. BACKGROUND PIPELINE WORKER
# =============================================================================
async def run_job_pipeline(job_id: str, raw_image_path: Path) -> None:
    job = JOBS_DB[job_id]
    job_dir = raw_image_path.parent

    try:
        job.status = "opencv_processing"
        processed_path = job_dir / "processed.jpg"
        image_b64 = preprocess_section_image(raw_image_path, processed_path)

        job.status = "ollama_analyzing"
        section_result = await analyze_with_ollama(image_b64, model=job.model)

        result_json_path = job_dir / "section_result.json"
        result_json_path.write_text(
            section_result.model_dump_json(by_alias=True, indent=2),
            encoding="utf-8",
        )

        job.status = "generating_xlsx"
        xlsx_path = job_dir / f"GeoSurf_{job_id}.xlsx"
        build_xlsx_from_section(section_result, xlsx_path)

        job.result = section_result
        job.status = "completed"
    except Exception as exc:
        job.status = "failed"
        job.error = str(exc)


# =============================================================================
# 7. FASTAPI APPLICATION & ENDPOINTS
# =============================================================================
app = FastAPI(title="GeoSurf 3D API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def serve_frontend():
    """Отдаёт geosurf_3d.html, если он лежит рядом с backend_ollama.py."""
    html_path = Path("geosurf_3d.html")
    if html_path.exists():
        return FileResponse(html_path)
    return {"service": "GeoSurf 3D API", "ollama_url": OLLAMA_URL, "model": OLLAMA_MODEL}


@app.post("/api/v1/jobs")
async def create_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    model: Optional[str] = None,
):
    """Принимает картинку разреза, создаёт отдельное задание и запускает пайплайн."""
    job_id = f"job-{uuid.uuid4().hex[:8]}"
    job_dir = JOBS_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(file.filename or "section.jpg").suffix or ".jpg"
    raw_path = job_dir / f"source{ext}"
    content = await file.read()
    raw_path.write_bytes(content)

    record = JobRecord(
        job_id=job_id,
        filename=file.filename or "section.jpg",
        status="queued",
        created_at=datetime.utcnow().isoformat() + "Z",
        model=model or OLLAMA_MODEL,
    )
    JOBS_DB[job_id] = record
    background_tasks.add_task(run_job_pipeline, job_id, raw_path)

    return record.model_dump(by_alias=True)


@app.get("/api/v1/jobs")
def list_jobs():
    """Возвращает список всех обработанных заданий."""
    return [j.model_dump(by_alias=True) for j in JOBS_DB.values()]


@app.get("/api/v1/jobs/{job_id}")
def get_job(job_id: str):
    """Возвращает статус обработки и SectionResult конкретного задания."""
    job = JOBS_DB.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return job.model_dump(by_alias=True)


@app.get("/api/v1/jobs/{job_id}/xlsx")
def download_job_xlsx(job_id: str):
    """Отдаёт сгенерированный Excel (.xlsx) для конкретного задания."""
    xlsx_path = JOBS_ROOT / job_id / f"GeoSurf_{job_id}.xlsx"
    if not xlsx_path.exists():
        raise HTTPException(status_code=404, detail="XLSX ещё не готов или задание не найдено")
    return FileResponse(
        path=xlsx_path,
        filename=f"GeoSurf_{job_id}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )