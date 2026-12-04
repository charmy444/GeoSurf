import json
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from pydantic import TypeAdapter, ValidationError

from .config import ROOT, Settings, load_settings
from .contracts import DraftPatch, ProfileHint
from .mock import DEMO_IMAGE, MockJob, MockJobs

PREFIX = "/api/v1"
HINTS = TypeAdapter(list[ProfileHint])


def problem(status: int, code: str, message: str, **details) -> HTTPException:
    return HTTPException(
        status_code=status,
        detail={"code": code, "message": message, "details": details},
    )


def create_app(settings: Settings | None = None, frontend_dist: Path | None = None) -> FastAPI:
    settings = settings or load_settings()
    dist = frontend_dist if frontend_dist is not None else ROOT / "frontend" / "dist"
    mock = MockJobs() if settings.mode == "mock" else None
    app = FastAPI(title="GeoSurf", docs_url=f"{PREFIX}/docs", openapi_url=f"{PREFIX}/openapi.json")

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        payload = error.detail if isinstance(error.detail, dict) else {
            "code": "http_error", "message": str(error.detail), "details": {},
        }
        return JSONResponse({"error": payload}, status_code=error.status_code, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_payload(_: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse({"error": {
            "code": "invalid_payload",
            "message": "Проверьте данные запроса",
            "details": {"fields": [list(issue["loc"]) for issue in error.errors()]},
        }}, status_code=422)

    def find_job(job_id: UUID) -> MockJob:
        job = mock.jobs.get(str(job_id)) if mock else None
        if job is None:
            raise problem(404, "job_not_found", "Задание не найдено")
        return job

    def finished_job(job_id: UUID) -> MockJob:
        job = find_job(job_id)
        if job.card(mock.clock())["status"] not in {"ready", "needs_input"}:
            raise problem(409, "result_unavailable", "Результат задания пока недоступен")
        return job

    @app.get(f"{PREFIX}/health")
    async def health():
        return {"status": "ok"}

    @app.get(f"{PREFIX}/demo/image")
    async def demo_image():
        if mock is None:
            raise problem(404, "demo_unavailable", "Синтетический пример доступен в режиме mock")
        return FileResponse(DEMO_IMAGE, media_type="image/png")

    @app.post(f"{PREFIX}/jobs", status_code=202)
    async def create_job(
        image: UploadFile = File(),
        legend: UploadFile | None = File(default=None),
        profile_hints: str | None = Form(default=None),
        mock_failure: bool = Form(default=False),
    ):
        if mock is None:
            raise problem(501, "extraction_not_available", "Каркас готов. Для проверки включите режим mock")
        if profile_hints:
            try:
                HINTS.validate_python(json.loads(profile_hints))
            except json.JSONDecodeError as error:
                raise problem(400, "invalid_json", "Области профилей заданы неверно") from error
            except ValidationError as error:
                raise problem(422, "invalid_payload", "Проверьте размеры областей профилей") from error
        limit = settings.max_upload_mib * 1024 * 1024
        data = await image.read(limit + 1)
        if len(data) > limit:
            raise problem(413, "upload_too_large", "Размер файла превышает лимит")
        try:
            with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as raster:
                if raster.width * raster.height > settings.max_image_pixels:
                    raise problem(413, "upload_too_large", "Размер изображения в пикселях превышает лимит")
                raster.verify()
        except Image.DecompressionBombError as error:
            raise problem(413, "upload_too_large", "Размер изображения в пикселях превышает лимит") from error
        except (UnidentifiedImageError, OSError, SyntaxError) as error:
            raise problem(415, "unsupported_image", "Ожидается читаемый JPG или PNG") from error

        job = mock.create(str(uuid4()), legend_uploaded=legend is not None, simulate_failure=mock_failure)
        return JSONResponse(
            job.card(job.started_at), status_code=202, headers={"Location": f"{PREFIX}/jobs/{job.job_id}"},
        )

    @app.get(f"{PREFIX}/jobs/{{job_id}}")
    async def job_card(job_id: UUID):
        job = find_job(job_id)
        return job.card(mock.clock())

    @app.get(f"{PREFIX}/jobs/{{job_id}}/image")
    async def job_image(job_id: UUID):
        find_job(job_id)
        return FileResponse(DEMO_IMAGE, media_type="image/png")

    @app.get(f"{PREFIX}/jobs/{{job_id}}/result")
    async def job_result(job_id: UUID):
        return finished_job(job_id).result()

    @app.patch(f"{PREFIX}/jobs/{{job_id}}/result")
    async def patch_result(job_id: UUID, update: DraftPatch):
        job = finished_job(job_id)
        if job.revision != update.revision:
            raise problem(409, "revision_conflict", "Результат уже изменён", revision=job.revision)
        issue = next(mock.validator.iter_errors(update.draft), None)
        if issue or update.draft["source"] != job.raw["source"]:
            path = list(issue.absolute_path) if issue else ["source"]
            raise problem(422, "invalid_payload", "Проверьте поля результата", path=path)
        job.draft = update.draft
        job.revision += 1
        return job.result()

    @app.post(f"{PREFIX}/jobs/{{job_id}}/retry", status_code=202)
    async def retry_job(job_id: UUID):
        job = find_job(job_id)
        now = mock.clock()
        if job.card(now)["status"] != "failed":
            raise problem(409, "retry_not_allowed", "Повтор доступен для завершившихся ошибкой задач")
        job.attempt += 1
        job.simulate_failure = False
        job.started_at = now
        return job.card(now)

    @app.get(f"{PREFIX}/jobs/{{job_id}}/export.xlsx")
    async def export_xlsx(job_id: UUID, revision: int | None = None):
        job = finished_job(job_id)
        if revision is not None and revision != job.revision:
            raise problem(409, "revision_conflict", "Результат уже изменён", revision=job.revision)
        if not job.result()["can_export"]:
            raise problem(409, "export_not_ready", "Сначала проверьте спорные значения")
        raise problem(501, "export_not_available", "Экспорт XLSX относится к задаче R0-003")

    # Keep unmatched API paths out of the frontend static mount.
    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PATCH"], include_in_schema=False)
    async def missing_api(path: str):
        raise problem(404, "not_found", "Маршрут API не найден")

    # Mount at startup so the same server can serve an offline production build.
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")

    return app


app = create_app()
