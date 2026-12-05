from __future__ import annotations

import os
from pathlib import Path

import pytest
from PIL import Image

from geosurf.config import load_settings
from geosurf.contracts import RectPx, Roi
from geosurf.recognition import TextReading, recognize
from geosurf.recognition.ocr import (
    OcrError,
    crop_roi,
    normalize_text_for_role,
    parse_tsv_words,
    recognize_text,
)

FIXTURE_IMG = Path(__file__).resolve().parents[1] / "fixtures" / "recognition-ocr-labels.png"


def _make_tsv(words_and_confs: list[tuple[str, str]]) -> str:
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = [header]
    for idx, (word, conf) in enumerate(words_and_confs, start=1):
        rows.append(f"5\t1\t1\t1\t1\t{idx}\t0\t0\t20\t10\t{conf}\t{word}")
    return "\n".join(rows) + "\n"


def test_normalize_preserves_leading_zeros_cyrillic_and_comma() -> None:
    assert normalize_text_for_role("№ 007320", "well_number") == ("007320", False)
    assert normalize_text_for_role("Ne 007320", "well_number") == ("007320", False)
    assert normalize_text_for_role("скв. DEMO-1А", "well_number") == ("DEMO-1А", False)
    assert normalize_text_for_role("УГВ 18,0 м", "groundwater_depth") == ("18.0", False)
    assert normalize_text_for_role("отм. устья 1 154,60 м", "mouth_elevation") == ("1154.60", False)
    assert normalize_text_for_role("гл. 101,1", "total_depth") == ("101.1", False)
    assert normalize_text_for_role("−2,5 м", "vertical_anchor") == ("-2.5", False)
    assert normalize_text_for_role("-2.0", "groundwater_depth") == (None, True)
    assert normalize_text_for_role("0,015%", "ore_label") == ("0.015", False)
    assert normalize_text_for_role("89,25–90,45", "ore_label") == ("89.25-90.45", False)
    assert normalize_text_for_role("18,0?", "groundwater_depth") == ("18.0", True)
    assert normalize_text_for_role("???", "well_number") == (None, True)


def test_recognize_text_status_and_evidence_coordinates() -> None:
    img = Image.new("RGB", (200, 100), "white")
    roi_good = Roi(roi_id="r_good", profile_id="p1", rect_px=RectPx(x=10, y=20, width=40, height=20), role="mouth_elevation")
    reading = recognize_text(img, roi_good, read_tsv=lambda _: _make_tsv([("1154,6", "93.5")]))
    assert reading.observation.status == "recognized"
    assert reading.observation.value == "1154.6"
    assert reading.observation.raw_text == "1154,6"
    assert reading.confidence == pytest.approx(93.5)
    assert reading.observation.points_px[0].x == pytest.approx(30.0)
    assert reading.observation.points_px[0].y == pytest.approx(30.0)

    # Low confidence downgrades to candidate while preserving raw_text & raster coords
    low = recognize_text(img, roi_good, read_tsv=lambda _: _make_tsv([("1154,6", "61.0")]))
    assert low.observation.status == "candidate"
    assert low.observation.value == "1154.6"

    # Clipped crop at image edge downgrades to candidate even with high confidence
    roi_clipped = Roi(roi_id="r_clip", profile_id="p1", rect_px=RectPx(x=180, y=85, width=40, height=30), role="total_depth")
    crop, was_clipped = crop_roi(img, roi_clipped)
    assert crop is not None and was_clipped is True
    clipped_reading = recognize_text(img, roi_clipped, read_tsv=lambda _: _make_tsv([("89,5", "96.0")]))
    assert clipped_reading.observation.status == "candidate"
    assert clipped_reading.observation.points_px[0].x <= 200.0
    assert clipped_reading.observation.points_px[0].y <= 100.0

    # Empty / out-of-bounds crop yields unknown
    roi_out = Roi(roi_id="r_out", profile_id="p1", rect_px=RectPx(x=250, y=10, width=20, height=20), role="well_number")
    out_reading = recognize_text(img, roi_out, read_tsv=lambda _: _make_tsv([("7320", "95.0")]))
    assert out_reading.observation.status == "unknown"
    assert out_reading.observation.value is None
    assert out_reading.observation.points_px == []

    # Missing text yields unknown
    empty_reading = recognize_text(img, roi_good, read_tsv=lambda _: _make_tsv([]))
    assert empty_reading.observation.status == "unknown"
    assert empty_reading.observation.value is None


def test_parse_tsv_uses_minimum_word_confidence() -> None:
    raw, conf = parse_tsv_words(_make_tsv([("УГВ", "95.0"), ("18,0", "72.0"), ("м", "91.0")]))
    assert raw == "УГВ 18,0 м"
    assert conf == pytest.approx(72.0)


def test_recognize_invokes_on_text_callback_for_diagnostics() -> None:
    img = Image.new("RGB", (200, 100), "white")
    rois = [
        Roi(roi_id="r1", profile_id="p1", rect_px=RectPx(x=10, y=10, width=40, height=20), role="well_number"),
        Roi(roi_id="r2", profile_id="p1", rect_px=RectPx(x=60, y=10, width=40, height=20), role="lithology_pattern"),
    ]
    captured: list[TextReading] = []
    draft = recognize(img, rois, legend=None, read_tsv=lambda _: _make_tsv([("7321", "91.0")]), on_text=captured.append)
    assert len(draft.text_observations) == 1
    assert len(draft.class_observations) == 1
    assert draft.class_observations[0].status == "unknown"
    assert len(captured) == 1
    assert captured[0].confidence == pytest.approx(91.0)


def test_tesseract_missing_binary_raises_ocr_error(tmp_path: Path) -> None:
    settings = load_settings(environ={"GEOSURF_TESSERACT_CMD": str(tmp_path / "missing-tesseract.exe")})
    img = Image.new("RGB", (120, 40), "white")
    roi = Roi(roi_id="r_err", profile_id="p1", rect_px=RectPx(x=0, y=0, width=100, height=30), role="well_number")
    with pytest.raises(OcrError):
        recognize_text(img, roi, settings=settings)


def test_live_tesseract_reads_cyrillic_comma_and_leading_zeros() -> None:
    settings = load_settings()
    if not Path(settings.tesseract_cmd).is_file():
        pytest.skip("Local Tesseract executable not configured")
    tessdata_dir = Path(os.environ.get("TESSDATA_PREFIX", ""))
    if not (tessdata_dir / "rus.traineddata").is_file():
        pytest.skip("Russian tessdata not present in TESSDATA_PREFIX")

    img = Image.open(FIXTURE_IMG)
    r_well = recognize_text(
        img,
        Roi(roi_id="live_well", profile_id="p1", rect_px=RectPx(x=16, y=16, width=220, height=56), role="well_number"),
        settings=settings,
    )
    r_gw = recognize_text(
        img,
        Roi(roi_id="live_gw", profile_id="p1", rect_px=RectPx(x=16, y=88, width=260, height=56), role="groundwater_depth"),
        settings=settings,
    )
    assert r_well.observation.status == "recognized"
    assert r_well.observation.value == "007320"
    assert r_gw.observation.status == "recognized"
    assert r_gw.observation.value == "18.0"
