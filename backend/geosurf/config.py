import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    mode: Literal["local", "mock"] = "local"
    data_dir: Path = ROOT / "data"
    max_upload_mib: int = 25
    max_image_pixels: int = 30_000_000
    max_queued_jobs: int = 8
    tesseract_cmd: str = "tesseract"
    tesseract_lang: str = "eng+rus"
    ocr_timeout_seconds: int = 10
    assistant_mode: Literal["off", "polza"] = "off"
    polza_key: str = field(default="", repr=False)


def load_settings(
    root: Path = ROOT,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    values = dotenv_values(root / ".env")
    values.update(os.environ if environ is None else environ)
    mode = values.get("GEOSURF_MODE") or "local"
    if mode not in {"local", "mock"}:
        raise ValueError("GEOSURF_MODE должен быть local или mock")
    assistant = values.get("GEOSURF_ASSISTANT_MODE") or "off"
    if assistant not in {"off", "polza"}:
        raise ValueError("GEOSURF_ASSISTANT_MODE должен быть off или polza")

    def positive_int(key: str, default: int) -> int:
        try:
            number = int(values[key]) if values.get(key) else default
        except (TypeError, ValueError):
            number = 0
        if number <= 0:
            raise ValueError(f"{key} должен быть положительным целым")
        return number

    return Settings(
        mode=mode,
        data_dir=(root / (values.get("GEOSURF_DATA_DIR") or "data")).resolve(),
        max_upload_mib=positive_int("GEOSURF_MAX_UPLOAD_MIB", 25),
        max_image_pixels=positive_int("GEOSURF_MAX_IMAGE_PIXELS", 30_000_000),
        max_queued_jobs=positive_int("GEOSURF_MAX_QUEUED_JOBS", 8),
        tesseract_cmd=values.get("GEOSURF_TESSERACT_CMD") or "tesseract",
        tesseract_lang=values.get("GEOSURF_TESSERACT_LANG") or "eng+rus",
        ocr_timeout_seconds=positive_int("GEOSURF_OCR_TIMEOUT_SECONDS", 10),
        assistant_mode=assistant,
        polza_key=values.get("POLZA_API_KEY") or "",
    )
