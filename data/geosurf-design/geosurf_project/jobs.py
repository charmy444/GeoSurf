"""Локальная очередь. В каждом задании свой растр, результат и ревизия."""

import io
import json
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import RLock
from uuid import UUID, uuid4

from jsonschema import Draft202012Validator
from PIL import Image, ImageOps, UnidentifiedImageError


ROOT = Path(__file__).resolve().parents[1]
MAX_IMAGE_BYTES = 50 * 1024 * 1024
MAX_WORKBOOK_BYTES = 16 * 1024 * 1024
PROCESSING_PIXELS = 30_000_000
SOURCE_PIXELS = {"JPEG": 150_000_000, "PNG": 80_000_000}
SCHEMA = Draft202012Validator(json.loads(
    (Path(__file__).with_name("section-result.schema.json")).read_text(encoding="utf-8")
))
log = logging.getLogger(__name__)


class JobError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def decode_image(payload: bytes) -> Image.Image:
    """Подготовить растр, сохранив пропорции и ориентацию исходного изображения."""
    try:
        with Image.open(io.BytesIO(payload)) as source:
            limit = SOURCE_PIXELS.get(source.format)
            if limit is None:
                raise JobError(415, "unsupported_image", "Поддерживаются только JPG и PNG.")
            pixels = source.width * source.height
            if pixels > limit:
                raise JobError(
                    413, "upload_too_large",
                    f"Разрешение этого изображения превышает {limit // 1_000_000} Мп. Уменьшите его и загрузите снова.",
                )
            if pixels > PROCESSING_PIXELS:
                scale = math.sqrt(PROCESSING_PIXELS / pixels)
                width = max(1, min(PROCESSING_PIXELS, int(source.width * scale)))
                height = max(1, min(PROCESSING_PIXELS // width, int(source.height * scale)))
                if source.format == "JPEG" and pixels > 2 * PROCESSING_PIXELS:
                    source.draft("RGB", (max(1, source.width // 2), max(1, source.height // 2)))
                source.thumbnail((width, height), Image.Resampling.LANCZOS)
            return ImageOps.exif_transpose(source).convert("RGB")
    except Image.DecompressionBombError as error:
        raise JobError(413, "upload_too_large", "Разрешение изображения слишком большое. Уменьшите его и загрузите снова.") from error
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise JobError(415, "unsupported_image", "Не удалось открыть изображение. Проверьте JPG или PNG.") from error


def write_json(path: Path, payload: dict):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def make_warning(code: str, message: str, well_id: str | None = None, field: str | None = None) -> dict:
    target = {}
    if well_id:
        target["entity_id"] = well_id
    if field:
        target["field"] = field
    severity = "info" if code == "source_note" else "blocking"
    return {"code": code, "severity": severity, "message": message, "target": target}


def check_result(draft: dict, source_messages=(), alignment_warnings=()) -> dict:
    SCHEMA.validate(draft)
    wells = [well for profile in draft["profiles"] for well in profile["wells"]]
    warnings = [make_warning("source_note", note) for note in dict.fromkeys(source_messages)]
    warnings.extend(make_warning("source_alignment", note) for note in alignment_warnings)
    if not wells:
        warnings.append(make_warning("no_wells", "Устья не найдены. Загрузите более чёткий скан или приложите XLSX."))
    for well in wells:
        label = well["number"]["value"] or "скважина без номера"
        checks = (
            ("number", "номер"),
            ("mouth_elevation_m", "отметка устья"),
        )
        for field, name in checks:
            if well[field]["value"] is None:
                warnings.append(make_warning("unknown_field", f"{label}: {name} ещё требует проверки.", well["well_id"], field))
        if not well["layers"]:
            warnings.append(make_warning("unknown_layers", f"{label}: нет подтверждённых границ слоёв. Можно приложить XLSX.", well["well_id"], "layers"))
        elif any(layer["lithology_class_id"]["value"] is None or layer["bottom_elevation_m"]["value"] is None for layer in well["layers"]):
            warnings.append(make_warning("unknown_layers", f"{label}: у части слоёв не определены порода или подошва.", well["well_id"], "layers"))
        elif any(layer["lithology_class_id"]["status"] == "candidate" or layer["bottom_elevation_m"]["status"] == "candidate" for layer in well["layers"]):
            warnings.append(make_warning("candidate_layers", f"{label}: границы или породы распознаны предварительно.", well["well_id"], "layers"))
    complete = bool(wells) and not any(warning["severity"] == "blocking" for warning in warnings)
    return {"warnings": warnings, "can_export": bool(wells), "complete": complete}


class Jobs:
    """Один процесс HTTP и один обработчик. Незавершённое задание можно повторить."""

    def __init__(self, directory: Path, max_queue: int = 8):
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.max_queue = max_queue
        self.lock = RLock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="geosurf")
        self.pending: set[UUID] = set()
        for entry in self.directory.glob("*/job.json"):
            metadata = read_json(entry)
            if metadata["status"] in {"queued", "running"}:
                metadata.update(status="interrupted", progress={"stage": "interrupted", "percent": 100},
                                error={"code": "interrupted", "message": "Сервер остановился во время обработки. Повторите задание."})
                write_json(entry, metadata)

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=False)

    def job_dir(self, job_id: UUID) -> Path:
        directory = self.directory / str(job_id)
        if not (directory / "job.json").is_file():
            raise JobError(404, "job_not_found", "Задание не найдено.")
        return directory

    def card(self, job_id: UUID) -> dict:
        with self.lock:
            return read_json(self.job_dir(job_id) / "job.json")

    def update(self, job_id: UUID, **values):
        with self.lock:
            state = self.card(job_id)
            state.update(values)
            write_json(self.job_dir(job_id) / "job.json", state)
            return state

    def stage(self, job_id: UUID, name: str, percent: int):
        self.update(job_id, status="running", progress={"stage": name, "percent": percent})

    def create(self, image: Image.Image, name: str, workbook: bytes | None, *, original: bytes | None = None,
               recognition: str = "local", legend: Image.Image | None = None) -> dict:
        with self.lock:
            if len(self.pending) >= self.max_queue:
                raise JobError(429, "queue_full", "Очередь заполнена. Повторите загрузку позже.")
            identifier = uuid4()
            directory = self.directory / str(identifier)
            directory.mkdir()
            image.save(directory / "scan.png", format="PNG")
            if original is not None:
                source_name = "original.png" if original.startswith(b"\x89PNG\r\n\x1a\n") else "original.jpg"
                (directory / source_name).write_bytes(original)
            if workbook is not None:
                (directory / "workbook.xlsx").write_bytes(workbook)
            if legend is not None:
                legend.save(directory / "legend.png", format="PNG")
            metadata = {
                "job_id": str(identifier), "status": "queued", "progress": {"stage": "queued", "percent": 0},
                "attempt": 1, "revision": None, "legend_uploaded": legend is not None, "error": None,
                "name": name, "recognition": recognition,
            }
            write_json(directory / "job.json", metadata)
            self.enqueue(identifier)
            return metadata

    def enqueue(self, job_id: UUID):
        self.pending.add(job_id)
        self.pool.submit(self.run, job_id)

    def retry(self, job_id: UUID) -> dict:
        with self.lock:
            card = self.card(job_id)
            if card["status"] not in {"failed", "interrupted"} or job_id in self.pending:
                raise JobError(409, "retry_not_allowed", "Повторить можно только ошибочное или прерванное задание.")
            if len(self.pending) >= self.max_queue:
                raise JobError(429, "queue_full", "Очередь заполнена.")
            result = self.update(job_id, status="queued", progress={"stage": "queued", "percent": 0},
                                 attempt=card["attempt"] + 1, revision=None, error=None)
            self.enqueue(job_id)
            return result

    def run(self, job_id: UUID):
        try:
            from .section import build_section, read_workbook
            from .vision import inspect_image

            directory = self.job_dir(job_id)
            card = self.card(job_id)
            self.stage(job_id, "geometry", 15)
            with Image.open(directory / "scan.png") as original:
                size = original.size
            recognition = card.get("recognition", "local")
            review = None
            if recognition == "polza":
                from .polza import RecognitionError, recognize

                self.stage(job_id, "polza_preparation", 20)
                try:
                    draft, review = recognize(directory, card, size, lambda: self.stage(job_id, "polza_request", 55))
                except RecognitionError as error:
                    raise JobError(422, error.code, str(error)) from error
                self.stage(job_id, "resolve", 88)
                checks = check_result(draft, ["Предварительные данные. Сверьте значения с исходным разрезом и легендой."])
                checks["complete"] = False
            else:
                reference = None
                workbook_path = directory / "workbook.xlsx"
                if workbook_path.exists():
                    try:
                        reference = read_workbook(workbook_path.read_bytes())
                    except (ValueError, KeyError) as error:
                        raise JobError(422, "invalid_workbook", str(error) or "Не удалось прочитать XLSX.") from error
                self.stage(job_id, "recognition", 50)
                with Image.open(directory / "scan.png") as original:
                    measurements = inspect_image(original.convert("RGB"), expected_count=len(reference) if reference else None)
                self.stage(job_id, "resolve", 88)
                draft = build_section(card["name"], *size, measurements, reference)
                checks = check_result(draft, measurements.get("warnings", ()), measurements.get("alignment_warnings", ()))
            result = {"job_id": str(job_id), "revision": 0, "raw": draft, "draft": draft, "recognition": recognition, **checks}
            if recognition == "polza":
                result.update(review=review, can_download_review=True)
            status = "ready" if checks["complete"] else "needs_input"
            with self.lock:
                write_json(directory / "result.json", result)
                self.update(job_id, status=status, revision=0, progress={
                    "stage": "complete" if status == "ready" else "review", "percent": 100,
                })
        except JobError as error:
            self.update(job_id, status="failed", progress={"stage": "failed", "percent": 100},
                        error={"code": error.code, "message": error.message})
        except Exception:
            log.exception("Не удалось обработать задание %s", job_id)
            self.update(job_id, status="failed", progress={"stage": "failed", "percent": 100},
                        error={"code": "processing_failed", "message": "Не удалось обработать разрез. Сведения доступны в журнале сервера."})
        finally:
            with self.lock:
                self.pending.discard(job_id)

    def result(self, job_id: UUID) -> dict:
        with self.lock:
            if self.card(job_id)["status"] not in {"ready", "needs_input"}:
                raise JobError(409, "result_unavailable", "Результат ещё не готов.")
            return read_json(self.job_dir(job_id) / "result.json")
