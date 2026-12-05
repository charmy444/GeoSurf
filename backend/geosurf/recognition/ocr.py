"""Offline Tesseract OCR and role-aware normalization for GeoSurf ROIs."""

from __future__ import annotations

import csv
import io
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import partial

from PIL import Image, ImageOps

from ..config import Settings, load_settings
from ..contracts import ObservationStatus, PointPx, Roi, RoiRole, TextObservation

_RECOGNIZED_CONFIDENCE = 85.0
_MIN_UPSCALED_HEIGHT = 48
_MIN_UPSCALED_WIDTH = 120
_NON_NEGATIVE_DEPTH_ROLES = {"groundwater_depth", "total_depth"}
_NUMERIC_ROLES = {
    "mouth_elevation",
    "groundwater_depth",
    "total_depth",
    "horizontal_anchor",
    "vertical_anchor",
}

_WELL_PREFIX_RE = re.compile(
    r"^(?:(?:скв\.?|скважина)\s*)?(?:№|N[eoоº°]\.?\s*)?",
    re.IGNORECASE,
)
_ROLE_PREFIXES = {
    "mouth_elevation": re.compile(
        r"^(?:отм(?:етка)?\.?\s*(?:устья)?|устье)\s*[:=\-]?\s*",
        re.IGNORECASE,
    ),
    "groundwater_depth": re.compile(
        r"^(?:угв|глубина(?:\s+до\s+воды)?|глуб\.?\s*вод[ыа]?)\s*[:=\-]?\s*",
        re.IGNORECASE,
    ),
    "total_depth": re.compile(
        r"^(?:гл(?:убина)?\.?\s*(?:забоя)?|забой)\s*[:=\-]?\s*",
        re.IGNORECASE,
    ),
    "horizontal_anchor": re.compile(r"^(?:ст(?:анция)?\.?|пк)\s*[:=\-]?\s*", re.IGNORECASE),
    "vertical_anchor": re.compile(r"^(?:гор(?:изонт)?\.?|отм\.?)\s*[:=\-]?\s*", re.IGNORECASE),
}
_UNIT_SUFFIX_RE = re.compile(r"(?:\s*(?:м|m|п\.?м\.?)\.?\s*)$", re.IGNORECASE)
_SPACE_IN_NUMBER_RE = re.compile(r"(?<=\d)\s+(?=\d)")
_STRICT_NUMBER_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_ORE_PERCENT_RE = re.compile(r"^([+-]?\d+(?:\.\d+)?)\s*%?$")
_ORE_RANGE_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)(?:[-–—\d.\s]*)$")


class OcrError(RuntimeError):
    """Raised when the configured local OCR engine cannot process a crop."""


@dataclass(frozen=True)
class TextReading:
    """Wire-level TextObservation paired with raw engine confidence."""

    observation: TextObservation
    confidence: float | None


def crop_roi(image: Image.Image, roi: Roi) -> tuple[Image.Image | None, bool]:
    """Crop a ROI from the image, returning (crop_or_none, was_clipped)."""
    width, height = image.size
    rect = roi.rect_px
    x0 = max(0, min(rect.x, width))
    y0 = max(0, min(rect.y, height))
    x1 = max(0, min(rect.x + rect.width, width))
    y1 = max(0, min(rect.y + rect.height, height))
    if x1 <= x0 or y1 <= y0:
        return None, True
    was_clipped = (x0, y0, x1, y1) != (rect.x, rect.y, rect.x + rect.width, rect.y + rect.height)
    return image.crop((x0, y0, x1, y1)), was_clipped


def _clipped_center(image: Image.Image, roi: Roi) -> PointPx | None:
    width, height = image.size
    rect = roi.rect_px
    x0 = max(0, min(rect.x, width))
    y0 = max(0, min(rect.y, height))
    x1 = max(0, min(rect.x + rect.width, width))
    y1 = max(0, min(rect.y + rect.height, height))
    if x1 <= x0 or y1 <= y0:
        return None
    return PointPx(x=(x0 + x1) / 2.0, y=(y0 + y1) / 2.0)


def _prepare_for_tesseract(crop: Image.Image) -> Image.Image:
    gray = ImageOps.grayscale(crop)
    w, h = gray.size
    if h < _MIN_UPSCALED_HEIGHT or w < _MIN_UPSCALED_WIDTH:
        scale = max(3, (_MIN_UPSCALED_HEIGHT + h - 1) // max(1, h))
        gray = gray.resize((w * scale, h * scale), Image.Resampling.BICUBIC)
    return ImageOps.expand(gray, border=16, fill=255)


def tesseract_tsv(image: Image.Image, settings: Settings) -> str:
    """Invoke local Tesseract CLI on an image crop and return TSV output."""
    prepared = _prepare_for_tesseract(image)
    with io.BytesIO() as buf:
        prepared.save(buf, format="PNG")
        payload = buf.getvalue()

    cmd = [
        settings.tesseract_cmd,
        "stdin",
        "stdout",
        "-l",
        settings.tesseract_lang,
        "--psm",
        "7",
        "tsv",
    ]
    try:
        completed = subprocess.run(
            cmd,
            input=payload,
            capture_output=True,
            timeout=settings.ocr_timeout_seconds,
            check=True,
        )
    except FileNotFoundError as exc:
        raise OcrError("Не найден локальный Tesseract. Проверьте GEOSURF_TESSERACT_CMD.") from exc
    except subprocess.TimeoutExpired as exc:
        raise OcrError("Превышен таймаут обработки Tesseract OCR.") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        raise OcrError("Ошибка запуска Tesseract. Проверьте установку и языки GEOSURF_TESSERACT_LANG.") from exc

    return completed.stdout.decode("utf-8-sig", errors="replace")


def parse_tsv_words(tsv: str) -> tuple[str, float | None]:
    """Extract joined recognized text and minimum token confidence from Tesseract TSV."""
    words: list[str] = []
    confidences: list[float] = []
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t")
    for row in reader:
        text = (row.get("text") or "").strip()
        if not text:
            continue
        words.append(text)
        raw_conf = (row.get("conf") or "").strip()
        try:
            conf_val = float(raw_conf)
        except ValueError:
            continue
        if conf_val >= 0.0:
            confidences.append(conf_val)

    joined = " ".join(words)
    if not confidences:
        return joined, None
    return joined, min(confidences)


def normalize_text_for_role(raw_text: str, role: RoiRole) -> tuple[str | None, bool]:
    """Normalize OCR text according to ROI role. Returns (value_or_none, has_ambiguity)."""
    cleaned = " ".join(raw_text.split())
    if not cleaned:
        return None, True

    has_ambiguity = "?" in cleaned or "~" in cleaned
    candidate = cleaned.replace("?", "").replace("~", "").strip()
    if not candidate:
        return None, True

    if role == "well_number":
        stripped = _WELL_PREFIX_RE.sub("", candidate).strip(" .,:;")
        stripped = _SPACE_IN_NUMBER_RE.sub("", stripped)
        if not stripped or not re.search(r"[0-9A-Za-zА-Яа-яЁё]", stripped):
            return None, True
        return stripped, has_ambiguity

    if role == "ore_label":
        norm = candidate.replace(",", ".").replace("−", "-").replace("–", "-").replace("—", "-")
        norm = _SPACE_IN_NUMBER_RE.sub("", norm).strip()
        pct_match = _ORE_PERCENT_RE.fullmatch(norm)
        if pct_match:
            try:
                num = Decimal(pct_match.group(1))
            except InvalidOperation:
                return None, True
            if not num.is_finite() or num < 0:
                return None, True
            return pct_match.group(1), has_ambiguity
        rng_match = _ORE_RANGE_RE.fullmatch(norm)
        if rng_match:
            return f"{rng_match.group(1)}-{rng_match.group(2)}", has_ambiguity
        return None, True

    if role in _NUMERIC_ROLES:
        prefix_re = _ROLE_PREFIXES.get(role)
        if prefix_re is not None:
            candidate = prefix_re.sub("", candidate)
        candidate = _UNIT_SUFFIX_RE.sub("", candidate).strip()
        candidate = candidate.replace(",", ".").replace("−", "-").replace("–", "-").replace("—", "-")
        candidate = _SPACE_IN_NUMBER_RE.sub("", candidate).strip()
        if not _STRICT_NUMBER_RE.fullmatch(candidate):
            return None, True
        try:
            dec = Decimal(candidate)
        except InvalidOperation:
            return None, True
        if not dec.is_finite():
            return None, True
        if role in _NON_NEGATIVE_DEPTH_ROLES and dec < 0:
            return None, True
        return candidate, has_ambiguity

    return candidate, has_ambiguity


def recognize_text(
    image: Image.Image,
    roi: Roi,
    *,
    read_tsv: Callable[[Image.Image], str] | None = None,
    settings: Settings | None = None,
) -> TextReading:
    """Run local OCR on a single text ROI and produce a TextReading."""
    crop, was_clipped = crop_roi(image, roi)
    center = _clipped_center(image, roi)
    points_px = [center] if center is not None else []

    if crop is None:
        return TextReading(
            observation=TextObservation(
                roi_id=roi.roi_id,
                status="unknown",
                raw_text=None,
                value=None,
                points_px=[],
            ),
            confidence=None,
        )

    engine = read_tsv if read_tsv is not None else partial(tesseract_tsv, settings=settings or load_settings())
    tsv = engine(crop)
    raw_text, confidence = parse_tsv_words(tsv)
    if not raw_text:
        return TextReading(
            observation=TextObservation(
                roi_id=roi.roi_id,
                status="unknown",
                raw_text="",
                value=None,
                points_px=points_px,
            ),
            confidence=confidence,
        )

    value, has_ambiguity = normalize_text_for_role(raw_text, roi.role)
    status: ObservationStatus
    if value is None:
        status = "unknown"
    elif was_clipped or has_ambiguity or confidence is None or confidence < _RECOGNIZED_CONFIDENCE:
        status = "candidate"
    else:
        status = "recognized"

    return TextReading(
        observation=TextObservation(
            roi_id=roi.roi_id,
            status=status,
            raw_text=raw_text,
            value=value,
            points_px=points_px,
        ),
        confidence=confidence,
    )
