from __future__ import annotations

import pytest
from PIL import Image, ImageDraw

from geosurf.contracts import RectPx, Roi
from geosurf.recognition import LegendCatalog, normalize_ore_grade, recognize


def _make_hatch_swatch(
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    *,
    mode: str,
    step: int = 10,
    size: tuple[int, int] = (72, 72),
) -> Image.Image:
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    w, h = size
    if mode == "solid":
        return img
    if mode == "diag_pos":
        for x in range(-h, w + h, step):
            draw.line([(x, 0), (x + h, h)], fill=fg, width=2)
    elif mode == "diag_neg":
        for x in range(-h, w + h, step):
            draw.line([(x, h), (x + h, 0)], fill=fg, width=2)
    elif mode == "horiz_single":
        for y in range(2, h, step):
            draw.line([(0, y), (w, y)], fill=fg, width=2)
    elif mode == "horiz_double":
        for y in range(2, h, step * 2):
            draw.line([(0, y), (w, y)], fill=fg, width=2)
            if y + 3 < h:
                draw.line([(0, y + 3), (w, y + 3)], fill=fg, width=2)
    elif mode == "dots":
        for y in range(4, h, step):
            for x in range(4, w, step):
                draw.ellipse([(x - 2, y - 2), (x + 2, y + 2)], fill=fg)
    elif mode == "cross":
        for y in range(4, h, step):
            draw.line([(0, y), (w, y)], fill=fg, width=2)
        for x in range(4, w, step):
            draw.line([(x, 0), (x, h)], fill=fg, width=2)
    return img


def test_normalize_ore_grade_accepts_only_explicit_001_cutoffs() -> None:
    assert normalize_ore_grade("below_0_01") == "below_0_01"
    assert normalize_ore_grade("gte_0_01") == "gte_0_01"
    assert normalize_ore_grade("< 0,01%") == "below_0_01"
    assert normalize_ore_grade("менее 0.01 %") == "below_0_01"
    assert normalize_ore_grade(">= 0,01%") == "gte_0_01"
    assert normalize_ore_grade("≥ 0,01") == "gte_0_01"
    assert normalize_ore_grade("не менее 0,01%") == "gte_0_01"
    assert normalize_ore_grade("0,01% и более") == "gte_0_01"
    # Bare 0,01% or other thresholds must not guess a category
    assert normalize_ore_grade("0,01%") is None
    assert normalize_ore_grade(">= 0,05%") is None
    assert normalize_ore_grade("< 0,005%") is None


def test_legend_catalog_classifies_lithology_and_both_ore_grades() -> None:
    manifest = {
        "version": 1,
        "entries": [
            {"lithology_class_id": "lc_sand", "label": "Пески", "legend_ref": "demo:sand"},
            {"lithology_class_id": "lc_silt", "label": "Алевриты", "legend_ref": "demo:silt"},
            {"lithology_class_id": "lc_granite", "label": "Граниты", "legend_ref": "demo:granite"},
        ],
        "ore_symbols": [
            {"legend_ref": "demo:ore-high", "grade": "≥ 0,01%"},
            {"legend_ref": "demo:ore-low", "grade": "< 0,01%"},
        ],
    }
    samples = {
        "demo:sand": _make_hatch_swatch((235, 210, 150), (140, 100, 40), mode="dots", step=10),
        "demo:silt": _make_hatch_swatch((180, 210, 195), (50, 95, 75), mode="horiz_single", step=9),
        "demo:granite": _make_hatch_swatch((220, 185, 195), (120, 50, 75), mode="cross", step=14),
        "demo:ore-high": _make_hatch_swatch((245, 150, 150), (185, 20, 35), mode="diag_pos", step=10),
        "demo:ore-low": _make_hatch_swatch((250, 215, 170), (200, 110, 25), mode="diag_neg", step=10),
    }
    catalog = LegendCatalog.from_manifest(manifest, samples)

    canvas = Image.new("RGB", (400, 120), "white")
    canvas.paste(samples["demo:sand"], (10, 10))
    canvas.paste(samples["demo:ore-high"], (100, 10))
    canvas.paste(samples["demo:ore-low"], (190, 10))
    # Unknown bright neon solid fill should remain unknown
    canvas.paste(_make_hatch_swatch((20, 245, 240), (0, 0, 0), mode="solid"), (280, 10))

    rois = [
        Roi(roi_id="roi_sand", profile_id="p1", rect_px=RectPx(x=14, y=14, width=64, height=64), role="lithology_pattern"),
        Roi(roi_id="roi_high", profile_id="p1", rect_px=RectPx(x=104, y=14, width=64, height=64), role="ore_pattern"),
        Roi(roi_id="roi_low", profile_id="p1", rect_px=RectPx(x=194, y=14, width=64, height=64), role="ore_pattern"),
        Roi(roi_id="roi_unk", profile_id="p1", rect_px=RectPx(x=284, y=14, width=64, height=64), role="lithology_pattern"),
    ]
    draft = recognize(canvas, rois, legend=catalog)
    by_id = {obs.roi_id: obs for obs in draft.class_observations}

    assert by_id["roi_sand"].status == "recognized"
    assert by_id["roi_sand"].lithology_class_id == "lc_sand"
    assert by_id["roi_sand"].legend_ref == "demo:sand"

    assert by_id["roi_high"].status == "recognized"
    assert by_id["roi_high"].ore_grade == "gte_0_01"
    assert by_id["roi_high"].legend_ref == "demo:ore-high"

    assert by_id["roi_low"].status == "recognized"
    assert by_id["roi_low"].ore_grade == "below_0_01"
    assert by_id["roi_low"].legend_ref == "demo:ore-low"

    assert by_id["roi_unk"].status == "unknown"
    assert by_id["roi_unk"].lithology_class_id is None


def test_legend_distinguishes_single_vs_double_hatch_periodicity() -> None:
    manifest = {
        "version": 1,
        "entries": [
            {"lithology_class_id": "lc_single", "label": "Одиночный штрих", "legend_ref": "test:single"},
            {"lithology_class_id": "lc_double", "label": "Двойной штрих", "legend_ref": "test:double"},
        ],
        "ore_symbols": [],
    }
    single = _make_hatch_swatch((215, 220, 225), (45, 55, 70), mode="horiz_single", step=8, size=(80, 80))
    double = _make_hatch_swatch((215, 220, 225), (45, 55, 70), mode="horiz_double", step=8, size=(80, 80))
    catalog = LegendCatalog.from_manifest(manifest, {"test:single": single, "test:double": double})

    roi_s = Roi(roi_id="r_s", profile_id="p1", rect_px=RectPx(x=0, y=0, width=80, height=80), role="lithology_pattern")
    roi_d = Roi(roi_id="r_d", profile_id="p1", rect_px=RectPx(x=0, y=0, width=80, height=80), role="lithology_pattern")
    obs_s = catalog.classify(single, roi_s)
    obs_d = catalog.classify(double, roi_d)
    assert obs_s.lithology_class_id == "lc_single"
    assert obs_d.lithology_class_id == "lc_double"
    assert obs_s.status in {"recognized", "candidate"}
    assert obs_d.status in {"recognized", "candidate"}


def test_similar_hues_downgrade_to_candidate_and_invalid_manifest_rejected() -> None:
    manifest = {
        "version": 1,
        "entries": [
            {"lithology_class_id": "lc_a", "label": "Песок А", "legend_ref": "sim:a"},
            {"lithology_class_id": "lc_b", "label": "Песок Б", "legend_ref": "sim:b"},
        ],
        "ore_symbols": [],
    }
    swatch_a = _make_hatch_swatch((220, 200, 160), (0, 0, 0), mode="solid", size=(48, 48))
    swatch_b = _make_hatch_swatch((223, 202, 163), (0, 0, 0), mode="solid", size=(48, 48))
    catalog = LegendCatalog.from_manifest(manifest, {"sim:a": swatch_a, "sim:b": swatch_b})

    roi = Roi(roi_id="r_sim", profile_id="p1", rect_px=RectPx(x=0, y=0, width=48, height=48), role="lithology_pattern")
    obs = catalog.classify(swatch_a, roi)
    assert obs.status == "candidate"
    assert obs.legend_ref == "sim:a"

    with pytest.raises(ValueError):
        LegendCatalog.from_manifest({"version": 2, "entries": [], "ore_symbols": []}, {})
    with pytest.raises(ValueError):
        LegendCatalog.from_manifest(
            {"version": 1, "entries": [], "ore_symbols": [{"legend_ref": "x", "grade": "0,01%"}]},
            {"x": swatch_a},
        )
