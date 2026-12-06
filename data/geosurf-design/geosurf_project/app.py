"""HTTP API и веб-интерфейс GeoSurf."""

import os
import re
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .jobs import MAX_IMAGE_BYTES, MAX_WORKBOOK_BYTES, ROOT, JobError, Jobs, decode_image


@lru_cache(maxsize=2)
def example_view(read_only: bool = False) -> str:
    """Render the original example or its view-only presentation."""
    source = (ROOT / "geosurf_3d.html").read_text(encoding="utf-8")
    panel_toggle = ('<button class="panel-toggle" type="button" aria-label="Свернуть панель" '
                    'aria-controls="right-panel" aria-expanded="true" data-panel-toggle></button>')
    if read_only:
        marker = "<!-- ==================== MAIN APPLICATION SCRIPT ==================== -->"
        markup, script = source.split(marker, 1)
        header = (ROOT / "viewer" / "example-header.html").read_text(encoding="utf-8")
        markup = re.sub(r'<header\b[^>]*>.*?</header>', lambda _: header, markup, count=1, flags=re.DOTALL)
        markup = re.sub(r'<!-- =+ MODAL: UPLOAD & PIPELINE =+ -->.*?(?=<!-- TOAST CONTAINER -->)',
                        '', markup, flags=re.DOTALL)
        controls = '<div class="absolute top-3 left-3 z-20 flex flex-col gap-2">'
        title = """<div class="page-head example-heading">
        <div>
          <h1>Разрез_1<span class="accent" aria-hidden="true">.</span></h1>
          <p id="header-subtitle">Геологический разрез · Приложение 40</p>
        </div>
      </div>"""
        markup = markup.replace(controls, controls.replace("gap-2", "gap-2 example-view-controls") + title, 1)
        source = markup + marker + script
    else:
        source = source.replace('<header class="h-14 ', '<header class="legacy-header h-14 ', 1)
        logo = '<span class="site-logo" aria-hidden="true"></span>'
        source = re.sub(r'<div class="w-8 h-8 rounded-lg bg-gradient-to-br[^>]*>.*?</div>',
                        lambda _: logo, source, count=1, flags=re.DOTALL)
        source = re.sub(r'<h1 class="text-sm[^>]*>GeoSurf .*?</h1>',
                        lambda _: '<h1 class="brand legacy-title"><span class="brand-wordmark">GeoSurf</span></h1>',
                        source, count=1, flags=re.DOTALL)
        actions = '<div class="flex items-center gap-1.5 shrink-0">'
        toolbar = """<div class="viewer-toolbar" role="group" aria-label="Управление просмотром">
      <button class="site-return icon-button theme-toggle" type="button" aria-label="Тёмная тема" aria-pressed="false" data-theme-toggle></button>
      <button class="site-return icon-button" type="button" aria-label="Фото разреза" title="Фото разреза" data-section-photo="/example-assets/razrez-1.jpg"></button>
      <a class="site-return" href="/index.html">Вернуться на главную</a>
    </div>"""
        source = source.replace(actions, toolbar + actions, 1)
        source = re.sub(r'<button onclick="setCameraPreset\(\'iso\'\)"[^>]*>\s*<svg.*?Исходный ракурс.*?</button>',
                        '', source, count=1, flags=re.DOTALL)
        source = re.sub(r'<button onclick="toggleRightPanel\(\)"[^>]*>.*?</button>',
                        '', source, count=1, flags=re.DOTALL)
        subtitle_update = "      document.getElementById('header-subtitle').textContent ="
        source = source.replace(subtitle_update,
                                "      document.querySelector('[data-section-photo]').hidden = id !== 'razrez-1-app40';\n"
                                + subtitle_update, 1)
    dock = f"""<div class="inspector-dock example-inspector-dock">
      {panel_toggle}
      <aside id="right-panel" data-resizable-panel"""
    source = source.replace('<aside id="right-panel"', dock, 1).replace("</aside>", "</aside></div>", 1)
    source = re.sub(r'<!-- Bottom Hint Bar -->.*?(?=</main>)', '', source, count=1, flags=re.DOTALL)
    overlays_start = source.index("      // 4. Groundwater Level")
    overlays_end = source.index("      // 6. Dynamic Z and X Axes", overlays_start)
    source = source[:overlays_start] + """      const overlays = buildExampleOverlays(
        WELLS_DATA, (x, z, elevation) => new THREE.Vector3(xPercentToWorld(x), elevToWorldY(elevation), z),
        blockZMin, blockZMax, getCurrentCutZ(), zClipPlane, activeColors.ore,
        createMonotoneSpline(WELLS_DATA.map(w => w.x_percent), WELLS_DATA.map(w => w.water_z)),
        RAW_SURFACES.surface, BASE_ELEV, BLOCK_WIDTH, BLOCK_WIDTH * .0065 / Y_SCALE
      );
      waterGroup = overlays.water;
      frontWaterLine = overlays.waterFace;
      oreGroup = overlays.ore;
      oreCapItems = overlays.oreCaps;
      modelGroup.add(waterGroup, oreGroup);

""" + source[overlays_end:]
    source = source.replace("      clearGroup(modelGroup);", """      for (const group of [waterGroup, oreGroup]) {
        group?.traverse(object => {
          object.geometry?.dispose();
          object.material?.dispose();
        });
      }
      clearGroup(modelGroup);""", 1)
    source = source.replace("      requestAnimationFrame(animate);",
                            "      requestAnimationFrame(animate);\n      GeoSurfOverlays.animate();", 1)
    source = source.replace("Рудные тела (уран ≥ 0.01%)", "Урановые интервалы. Между скважинами — расчётные границы")
    source = source.replace("frontWaterLine.position.z = cutZ + 0.045;", "frontWaterLine.position.z = cutZ + 0.016;")
    theme = (
        '  <script src="/viewer/theme.js"></script>\n'
        '  <link rel="stylesheet" href="/palette.css">\n'
        '  <link rel="stylesheet" href="/site-chrome.css">\n'
        '  <link rel="stylesheet" href="/viewer/example-theme.css">\n'
        '  <script src="/viewer/geology-overlays.js"></script>\n'
        '  <script src="/viewer/example-overlays.js"></script>\n'
        '  <script defer src="/viewer/workspace.js"></script>\n'
        '  <script defer src="/viewer/example-theme.js"></script>\n'
    )
    return source.replace("</head>", theme + "</head>", 1)


async def upload_bytes(file: UploadFile, limit: int, label: str) -> bytes:
    if file.size and file.size > limit:
        raise JobError(413, "upload_too_large", f"{label} превышает {limit // (1024 * 1024)} МБ.")
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise JobError(413, "upload_too_large", f"{label} превышает {limit // (1024 * 1024)} МБ.")
    if not content:
        raise JobError(422, "empty_upload", f"{label} пуст.")
    return content


def create_app(data_dir: Path | None = None) -> FastAPI:
    directory = data_dir or Path(os.environ.get("GEOSURF_DATA_DIR", str(ROOT / "runtime")))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.jobs = Jobs(directory)
        try:
            yield
        finally:
            await run_in_threadpool(app.state.jobs.close)

    app = FastAPI(title="GeoSurf", version="0.1.0", lifespan=lifespan)
    base = "/api/v1"

    @app.exception_handler(JobError)
    async def handle_job_error(request: Request, error: JobError):
        return JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=error.status)

    def require_site_origin(request: Request):
        origin = request.headers.get("origin")
        if origin is not None and origin != str(request.base_url).rstrip("/"):
            raise JobError(403, "invalid_origin", "Запустите распознавание со страницы GeoSurf.")

    @app.get(f"{base}/health")
    def health():
        from .polza import configured

        return {
            "status": "ok", "ollama_configured": bool(os.environ.get("GEOSURF_OLLAMA_MODEL", "").strip()),
            "polza_configured": configured(),
        }

    @app.post(f"{base}/jobs", status_code=202)
    async def create_job(request: Request, image: UploadFile = File(), workbook: UploadFile | None = File(default=None),
                         recognition: str = Form(default="local"), legend: UploadFile | None = File(default=None)):
        if recognition not in {"local", "polza"}:
            raise JobError(422, "unknown_recognition", "Неизвестный режим обработки разреза.")
        if recognition == "polza":
            from .polza import configured

            require_site_origin(request)
            if not configured():
                raise JobError(503, "polza_unavailable", "Распознавание не настроено на сервере.")
            if workbook is not None:
                raise JobError(422, "polza_workbook_conflict", "Для распознавания загрузите разрез и легенду. XLSX нужен для локального режима.")
        elif legend is not None:
            raise JobError(422, "unexpected_legend", "Изображение легенды используется в режиме распознавания.")
        name = (image.filename or "Разрез").replace("\\", "/").rsplit("/", 1)[-1][:180] or "Разрез"
        image_bytes = await upload_bytes(image, MAX_IMAGE_BYTES, "Изображение")
        workbook_bytes = await upload_bytes(workbook, MAX_WORKBOOK_BYTES, "Таблица") if workbook is not None else None
        decoded = await run_in_threadpool(decode_image, image_bytes)
        decoded_legend = None
        if legend is not None:
            legend_bytes = await upload_bytes(legend, MAX_IMAGE_BYTES, "Легенда")
            try:
                decoded_legend = await run_in_threadpool(decode_image, legend_bytes)
            except JobError as error:
                raise JobError(error.status, error.code, f"Легенда. {error.message}") from error
        return await run_in_threadpool(
            request.app.state.jobs.create, decoded, name, workbook_bytes,
            original=image_bytes, recognition=recognition, legend=decoded_legend,
        )

    @app.get(f"{base}/jobs/{{job_id}}")
    def get_job(job_id: UUID, request: Request):
        return request.app.state.jobs.card(job_id)

    @app.get(f"{base}/jobs/{{job_id}}/result")
    def get_result(job_id: UUID, request: Request):
        jobs = request.app.state.jobs
        result = jobs.result(job_id)
        validation = {key: result[key] for key in ("warnings", "can_export", "complete")}
        return {**result, "status": "ready" if result["complete"] else "needs_input", "validation": validation}

    @app.get(f"{base}/jobs/{{job_id}}/image")
    def get_image(job_id: UUID, request: Request):
        image = request.app.state.jobs.job_dir(job_id) / "scan.png"
        return FileResponse(image, media_type="image/png")

    @app.get(f"{base}/jobs/{{job_id}}/original-image")
    def get_original_image(job_id: UUID, request: Request):
        directory = request.app.state.jobs.job_dir(job_id)
        for name, media_type in (("original.png", "image/png"), ("original.jpg", "image/jpeg")):
            path = directory / name
            if path.is_file():
                return FileResponse(path, media_type=media_type)
        return FileResponse(directory / "scan.png", media_type="image/png")

    @app.post(f"{base}/jobs/{{job_id}}/retry", status_code=202)
    def retry_job(job_id: UUID, request: Request):
        jobs = request.app.state.jobs
        if jobs.card(job_id).get("recognition") == "polza":
            require_site_origin(request)
        return jobs.retry(job_id)

    @app.get(f"{base}/jobs/{{job_id}}/export.xlsx")
    def download_workbook(job_id: UUID, request: Request, revision: int = Query(default=0, ge=0)):
        from .section import export_workbook

        jobs = request.app.state.jobs
        result = jobs.result(job_id)
        if revision != result["revision"]:
            raise JobError(409, "revision_mismatch", "Указанной ревизии нет.")
        if not result["can_export"]:
            raise JobError(409, "export_unavailable", "В результате пока нет скважин для выгрузки.")
        if result.get("recognition") == "polza":
            return polza_workbook(jobs, job_id, "main")
        filename = quote(f"GeoSurf-{str(job_id)[:8]}.xlsx")
        return Response(
            export_workbook(result["draft"]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )

    def polza_workbook(jobs, job_id, kind):
        from .polza import WORKBOOKS, output_dir

        path = output_dir(jobs.job_dir(job_id), jobs.card(job_id)["attempt"]) / WORKBOOKS[kind]
        if not path.is_file():
            raise JobError(404, "workbook_unavailable", "Файл выгрузки для этого задания отсутствует.")
        suffix = "-проверка" if kind == "review" else ""
        return FileResponse(path, filename=f"GeoSurf-{str(job_id)[:8]}{suffix}.xlsx",
                            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    @app.get(f"{base}/jobs/{{job_id}}/review.xlsx")
    def download_review(job_id: UUID, request: Request, revision: int = Query(default=0, ge=0)):
        jobs = request.app.state.jobs
        result = jobs.result(job_id)
        if revision != result["revision"]:
            raise JobError(409, "revision_mismatch", "Указанной ревизии нет.")
        if not result.get("can_download_review"):
            raise JobError(404, "review_unavailable", "Для этого задания нет отдельной книги проверки.")
        return polza_workbook(jobs, job_id, "review")

    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    def index():
        return FileResponse(ROOT / "index.html", media_type="text/html")

    @app.get("/styles.css", include_in_schema=False)
    def styles():
        return FileResponse(ROOT / "styles.css", media_type="text/css")

    @app.get("/palette.css", include_in_schema=False)
    def palette():
        return FileResponse(ROOT / "palette.css", media_type="text/css")

    @app.get("/site-chrome.css", include_in_schema=False)
    def site_chrome():
        return FileResponse(ROOT / "site-chrome.css", media_type="text/css")

    @app.get("/upload.js", include_in_schema=False)
    def upload_script():
        return FileResponse(ROOT / "upload.js", media_type="text/javascript")

    @app.get("/job-client.js", include_in_schema=False)
    def job_client():
        return FileResponse(ROOT / "job-client.js", media_type="text/javascript")

    @app.get("/viewer/example", response_class=HTMLResponse, include_in_schema=False)
    def open_example(mode: str = ""):
        return HTMLResponse(example_view(read_only=mode == "read"))

    app.mount("/viewer", StaticFiles(directory=ROOT / "viewer", html=True), name="viewer")
    app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")
    app.mount("/example-assets", StaticFiles(directory=ROOT / "example-assets"), name="example-assets")
    return app


app = create_app()
