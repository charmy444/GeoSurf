import io
import json
import os
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image, ImageDraw

from geosurf_project.__main__ import load_polza_env
from geosurf_project.app import create_app


MODEL_DRAFT = {
    "notes": "Сопоставление с легендой требует сверки.",
    "wells": [
        {
            "number": "007", "mouth_elevation_m": 120, "groundwater_depth_m": 0, "total_depth_m": 40,
            "layers": [
                {"bottom_elevation_m": 109, "description": "Песок", "needs_review": False},
                {"bottom_elevation_m": 80, "description": "Базальт", "needs_review": True},
            ],
            "ore_intervals": [
                {"top_depth_m": 14, "bottom_depth_m": 15, "category": "below_0_01", "percent": 0.006,
                 "legend_label": "=1+1"},
                {"top_depth_m": 22, "bottom_depth_m": 24, "category": "gte_0_01", "percent": 0.012},
            ],
        },
        {
            "number": "008", "mouth_elevation_m": 118, "groundwater_depth_m": None, "total_depth_m": 39,
            "layers": [
                {"bottom_elevation_m": 108, "description": "Песок", "needs_review": False},
                {"bottom_elevation_m": None, "description": None, "needs_review": True,
                 "notes": "Подошва закрыта подписью."},
            ],
            "ore_intervals": [],
        },
    ],
    "warnings": [
        {"scope": "layer", "well_index": 1, "well_number": "007", "layer_index": 2,
         "field": "description", "type": "uncertain_rock", "message": "Сверьте породу по легенде."},
        {"scope": "well", "well_index": 1, "well_number": "999",
         "type": "other", "message": "Подпись не сопоставлена."},
    ],
}


def provider_reply(finish="stop", content=None):
    message = json.dumps(MODEL_DRAFT, ensure_ascii=False) if content is None else content
    response = {"choices": [{"finish_reason": finish, "message": {"content": message}}]}
    return io.BytesIO(json.dumps(response, ensure_ascii=False).encode("utf-8"))


def png():
    image = Image.new("RGB", (480, 320), "white")
    draw = ImageDraw.Draw(image)
    for x in (100, 310):
        draw.line((x, 30, x, 260), fill="black", width=3)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class PolzaSettingsTest(unittest.TestCase):
    def test_dotenv_loads_polza_settings_and_retains_explicit_environment(self):
        with TemporaryDirectory() as temp, patch.dict(os.environ, {"GEOSURF_POLZA_ENABLED": "0"}, clear=True):
            env_file = Path(temp) / ".env"
            env_file.write_text(
                'POLZA_API_KEY="TEST_VALUE"\nGEOSURF_POLZA_ENABLED=1\nGEOSURF_DATA_DIR=./other\n',
                encoding="utf-8-sig",
            )
            load_polza_env(env_file)
            self.assertEqual(os.environ.get("POLZA_API_KEY"), "TEST_VALUE")
            self.assertEqual(os.environ.get("GEOSURF_POLZA_ENABLED"), "0")
            self.assertNotIn("GEOSURF_DATA_DIR", os.environ)


class PolzaIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"GEOSURF_POLZA_ENABLED": "1", "POLZA_API_KEY": "TEST_VALUE"}))
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.client = self.enterContext(TestClient(create_app(self.directory)))
        self.provider = self.enterContext(patch(
            "geosurf_project._section_to_xlsx.polza_crops.open_response",
            side_effect=lambda *args, **kwargs: provider_reply(),
        ))
        self.files = {"image": ("section.png", png(), "image/png"), "legend": ("legend.png", png(), "image/png")}

    def start(self, files=None):
        response = self.client.post("/api/v1/jobs", data={"recognition": "polza"}, files=files or self.files)
        self.assertEqual(response.status_code, 202)
        return f"/api/v1/jobs/{response.json()['job_id']}"

    def wait(self, job):
        end = monotonic() + 15
        while monotonic() < end:
            response = self.client.get(job)
            self.assertEqual(response.status_code, 200)
            card = response.json()
            if card["status"] not in ("queued", "running"):
                return card
            sleep(0.03)
        self.fail("Задание не завершилось")

    def test_completed_draft_review_and_both_workbooks(self):
        job = self.start()
        self.assertEqual(self.wait(job)["status"], "needs_input")
        self.provider.assert_called_once()
        request = self.provider.call_args.args[0]
        content = json.loads(request.data)["messages"][0]["content"]
        self.assertGreaterEqual(sum(item["type"] == "image_url" for item in content), 2)
        result = self.client.get(f"{job}/result").json()
        self.assertEqual(result["recognition"], "polza")
        self.assertFalse(result["complete"])
        wells = result["draft"]["profiles"][0]["wells"]
        self.assertEqual(wells[0]["number"]["value"], "007")
        self.assertEqual(wells[0]["groundwater_depth_m"]["value"], 0)
        self.assertIsNone(wells[1]["groundwater_depth_m"]["value"])
        self.assertEqual(wells[0]["axis_px"], [])
        self.assertEqual(wells[0]["mouth_elevation_m"]["evidence"][0]["source"], "model")
        self.assertEqual(len(wells[0]["ore_intervals"]), 2)
        self.assertIsNone(wells[1]["layers"][1]["lithology_class_id"]["value"])
        self.assertIsNone(wells[1]["ore_presence"]["value"])
        self.assertEqual(result["review"]["warnings"][0]["target"]["layer_id"], "ly_1_2")
        self.assertEqual(result["review"]["warnings"][1]["target"], {})
        self.assertEqual(result["review"]["warnings"][1]["target_status"], "unresolved")
        exports = self.client.get(f"{job}/export.xlsx"), self.client.get(f"{job}/review.xlsx")
        self.assertEqual([file.status_code for file in exports], [200, 200])
        for file in exports:
            self.assertIn("attachment", file.headers["content-disposition"])
        main, review = [load_workbook(io.BytesIO(file.content)) for file in exports]
        self.addCleanup(main.close)
        self.addCleanup(review.close)
        self.assertIn("Все интервалы", main.sheetnames)
        self.assertEqual(review.sheetnames, ["Проверка", "Оруденение"])
        self.assertIn("=1+1", [cell.value for cell in main.active[1]])
        self.assertFalse(any(cell.data_type == "f" for cell in main.active[1]))

    def test_incomplete_or_invalid_response_has_no_download(self):
        for finish, body, code in (("length", None, "polza_incomplete"),
                                   ("stop", "{broken", "polza_invalid_response")):
            with self.subTest(finish=finish):
                self.provider.side_effect = lambda *args, **kwargs: provider_reply(finish, body)
                job = self.start()
                self.assertEqual(self.wait(job)["error"]["code"], code)
                for resource in ("result", "export.xlsx", "review.xlsx"):
                    self.assertEqual(self.client.get(f"{job}/{resource}").status_code, 409)

    def test_provider_errors_distinguish_http_from_tls_without_exposing_response(self):
        private_body = b"private provider response"
        failures = (
            (HTTPError("https://polza.ai", 402, "Payment required", {}, io.BytesIO(private_body)),
             "polza_payment_required", "HTTP 402"),
            (URLError(ssl.SSLEOFError("private connection details")), "polza_tls", "Защищённое соединение"),
        )
        for error, code, message in failures:
            with self.subTest(code=code):
                self.provider.side_effect = error
                failure = self.wait(self.start())["error"]
                self.assertEqual(failure["code"], code)
                self.assertIn(message, failure["message"])
                self.assertNotIn("private", failure["message"])

    def test_missing_legend_or_disabled_provider_never_requests_model(self):
        job = self.start({"image": self.files["image"]})
        self.assertIn(self.wait(job)["error"]["code"], {"legend_ambiguous", "legend_ocr_unavailable", "legend_missing"})
        with patch.dict(os.environ, {"GEOSURF_POLZA_ENABLED": "0"}):
            response = self.client.post("/api/v1/jobs", data={"recognition": "polza"}, files=self.files)
        self.assertEqual(response.status_code, 503)
        self.provider.assert_not_called()

    def test_cloud_request_from_other_origin_is_rejected(self):
        response = self.client.post("/api/v1/jobs", headers={"Origin": "http://example.test"},
                                    data={"recognition": "polza"}, files=self.files)
        self.assertEqual(response.status_code, 403)
        self.provider.assert_not_called()
