import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from jsonschema import Draft202012Validator
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "docs" / "contracts"
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def client_for(app):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")


@pytest.fixture
def mock_time(monkeypatch):
    from geosurf import mock

    elapsed = [0.0]
    monkeypatch.setattr(mock, "monotonic", lambda: elapsed[0], raising=False)
    return elapsed


async def test_health_and_built_frontend(tmp_path):
    from geosurf.app import create_app
    from geosurf.config import Settings

    frontend = tmp_path / "dist"
    frontend.mkdir()
    (frontend / "index.html").write_text("<h1>GeoSurf</h1>", encoding="utf-8")
    async with client_for(create_app(Settings(), frontend_dist=frontend)) as client:

        assert (await client.get("/api/v1/health")).json() == {"status": "ok"}
        assert (await client.get("/")).text == "<h1>GeoSurf</h1>"
        assert (await client.get("/api/v1/unknown")).status_code == 404


async def test_mock_job_serves_aligned_image_and_contract(mock_time):
    from geosurf.app import create_app
    from geosurf.config import Settings

    async with client_for(create_app(Settings(mode="mock"))) as client:
        image = await client.get("/api/v1/demo/image")
        assert image.status_code == 200 and image.headers["content-type"] == "image/png"
        response = await client.post(
            "/api/v1/jobs",
            files={"image": ("synthetic.png", image.content, "image/png")},
        )
        assert response.status_code == 202
        job_url = response.headers["location"]
        assert (await client.get(job_url)).json()["status"] == "queued"
        assert (await client.get(f"{job_url}/result")).status_code == 409
        mock_time[0] = 0.1
        assert (await client.get(job_url)).json()["status"] == "running"
        mock_time[0] = 3.0
        assert (await client.get(job_url)).json()["status"] == "needs_input"
        result = (await client.get(f"{job_url}/result")).json()
        assert result["revision"] == 0
        assert result["raw"] == result["draft"]
        validator = Draft202012Validator(json.loads(
            (CONTRACTS / "section-result.schema.json").read_text(encoding="utf-8")
        ))
        validator.validate(result["raw"])
        assert result["raw"]["profiles"][0]["wells"][1]["well_id"] == "wl_demo_3"
        assert result["warnings"][0]["severity"] == "blocking"
        assert result["can_export"] is False
        assert (await client.get(f"{job_url}/image")).content == image.content
        source = result["raw"]["source"]
        with Image.open(CONTRACTS / source["filename"]) as raster:
            assert raster.size == (source["width_px"], source["height_px"])


async def test_local_mode_never_returns_mock_data():
    from geosurf.app import create_app
    from geosurf.config import Settings

    async with client_for(create_app(Settings(mode="local"))) as client:
        assert (await client.get("/api/v1/demo/image")).status_code == 404
        response = await client.post(
            "/api/v1/jobs",
            files={"image": ("section.png", b"sample", "image/png")},
        )
        assert response.status_code == 501
        assert response.json()["error"]["code"] == "extraction_not_available"


async def test_mock_revision_conflict_keeps_initial_snapshot(mock_time):
    from geosurf.app import create_app
    from geosurf.config import Settings

    async with client_for(create_app(Settings(mode="mock"))) as client:
        image = (await client.get("/api/v1/demo/image")).content
        job = await client.post("/api/v1/jobs", files={"image": ("example.png", image, "image/png")})
        mock_time[0] = 3.0
        result_url = job.headers["location"] + "/result"
        original = (await client.get(result_url)).json()
        draft = original["draft"]
        layer_class = draft["profiles"][1]["wells"][0]["layers"][0]["lithology_class_id"]
        layer_class["status"] = "confirmed"
        saved = await client.patch(result_url, json={"revision": 0, "draft": draft})
        assert saved.status_code == 200
        assert saved.json()["revision"] == 1
        assert saved.json()["raw"] == original["raw"]
        assert saved.json()["can_export"] is True
        conflict = await client.patch(result_url, json={"revision": 0, "draft": draft})
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "revision_conflict"


async def test_mock_rejects_non_raster():
    from geosurf.app import create_app
    from geosurf.config import Settings

    async with client_for(create_app(Settings(mode="mock"))) as client:
        response = await client.post("/api/v1/jobs", files={"image": ("fake.png", b"not an image", "image/png")})
        assert response.status_code == 415
        assert response.json()["error"]["code"] == "unsupported_image"


async def test_mock_processing_failure_retries_under_same_job(mock_time):
    from geosurf.app import create_app
    from geosurf.config import Settings

    async with client_for(create_app(Settings(mode="mock"))) as client:
        image = (await client.get("/api/v1/demo/image")).content
        response = await client.post(
            "/api/v1/jobs",
            files={"image": ("example.png", image, "image/png")},
            data={"mock_failure": "true"},
        )
        location = response.headers["Location"]
        mock_time[0] = 3.0
        failed = (await client.get(location)).json()
        assert failed["status"] == "failed"
        assert failed["error"]["code"] == "mock_failure"
        assert (await client.get(f"{location}/result")).status_code == 409
        retried = await client.post(f"{location}/retry")
        assert retried.status_code == 202
        assert retried.json()["attempt"] == 2
        assert retried.json()["job_id"] == failed["job_id"]
        mock_time[0] = 6.0
        assert (await client.get(location)).json()["status"] == "needs_input"


async def test_mock_draft_without_a_well_stays_in_review(mock_time):
    from geosurf.app import create_app
    from geosurf.config import Settings

    async with client_for(create_app(Settings(mode="mock"))) as client:
        image = (await client.get("/api/v1/demo/image")).content
        job = await client.post("/api/v1/jobs", files={"image": ("example.png", image, "image/png")})
        mock_time[0] = 3.0
        result_url = job.headers["location"] + "/result"
        draft = (await client.get(result_url)).json()["draft"]
        draft["profiles"] = []

        updated = await client.patch(result_url, json={"revision": 0, "draft": draft})
        assert updated.status_code == 200
        assert updated.json()["can_export"] is False
        assert (await client.get(job.headers["location"])).json()["status"] == "needs_input"
