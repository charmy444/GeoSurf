from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from geosurf.recognition import (
    score_lithology,
    score_lithology_sensitivity,
    score_ocr,
    score_ore_intervals,
    validate_result,
)

ROOT = Path(__file__).resolve().parents[2]
DEMO_RESULT_PATH = ROOT / "docs" / "contracts" / "demo-result.json"
BENCHMARK_PATH = ROOT / "tests" / "fixtures" / "recognition-benchmark.json"


def _load_demo() -> dict:
    return json.loads(DEMO_RESULT_PATH.read_text(encoding="utf-8"))


def _load_benchmark() -> dict:
    return json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))


def test_validate_result_on_demo_fixture_flags_expected_unknown_class() -> None:
    demo = _load_demo()
    findings = validate_result(demo)
    codes = {(f.entity_id, f.field, f.code) for f in findings}
    assert ("ly_demo_2_1", "lithology_class_id", "legend_unmatched") in codes
    # Every finding carries raster coordinates for UI highlighting
    assert all(f.evidence and any(ev.get("points_px") for ev in f.evidence) for f in findings)


def test_validate_result_catches_depth_order_legend_and_ore_conflicts() -> None:
    bench = _load_benchmark()
    findings = validate_result(bench, tolerance_m=0.35)
    by_code = {(f.entity_id, f.code): f for f in findings}

    # Case 7321-like: OCR label "89,25-90,45" vs geometry 89.0-90.15 -> > 0.35m difference on bottom (0.30m vs 0.25m, wait let's check both)
    # Wait: |89.25 - 89.0| = 0.25 <= 0.35, |90.45 - 90.15| = 0.30 <= 0.35 at 0.35m, so test at 0.20m too AND check 7350-like grade conflict!
    assert ("in_bench_1_2", "ore_grade_label_conflict") in by_code
    assert by_code[("in_bench_1_2", "ore_grade_label_conflict")].severity == "blocking"

    # At tolerance 0.20m, the 0.25m/0.30m label-vs-geometry discrepancy is flagged cleanly
    tight_findings = validate_result(bench, tolerance_m=0.20)
    assert any(f.entity_id == "in_bench_1_1" and f.code == "ore_label_geometry_conflict" for f in tight_findings)

    # Test layer order violation & depth inconsistency
    broken = copy.deepcopy(bench)
    well = broken["profiles"][0]["wells"][0]
    well["bottom_elevation_m"]["value"] = 30.0
    well["layers"][1]["bottom_elevation_m"]["value"] = 90.0  # > prev 85.0
    well["ore_intervals"][0]["grade"]["evidence"] = [{"source": "ocr", "points_px": [{"x": 220, "y": 445}]}]  # no legend_ref
    broken_findings = validate_result(broken)
    broken_codes = {f.code for f in broken_findings}
    assert "depth_inconsistent" in broken_codes
    assert "layer_order_invalid" in broken_codes
    assert "ore_grade_missing_legend" in broken_codes


def test_score_ocr_formula_and_normalization() -> None:
    expected = {"w1.num": "007320", "w1.mouth": "1145.5", "w1.gw": "14.0"}
    predicted = {"w1.num": "007320", "w1.mouth": "1145,5", "w1.gw": "15.0"}
    metric = score_ocr(expected, predicted)
    # Total chars = 6 + 6 + 4 = 16; 1 edit ('4' -> '5') => 100 * (1 - 1/16) = 93.75
    assert metric.total_chars == 16
    assert metric.edit_errors == 1
    assert metric.exact_fields == 2
    assert metric.accuracy == pytest.approx(93.75)


def test_score_lithology_and_sensitivity_thresholds() -> None:
    expected = {
        "w1": [(107.0, "lc_sand"), (102.0, "lc_silt"), (94.0, "lc_granite")],
        "w2": [(None, "lc_clay")],
    }
    predicted = {
        "w1": [(106.75, "lc_sand"), (102.1, "lc_wrong"), (94.0, "lc_granite"), (90.0, "lc_extra")],
        "w2": [(99.0, "lc_clay")],  # expected bottom is None -> unmatched extra
    }
    sens = score_lithology_sensitivity(expected, predicted, tolerances=(0.20, 0.35, 0.50))
    # At 0.20m: 106.75 (err 0.25) misses, so only 102.1 and 94.0 match; C=1 (94.0), N=4, F=5-2=3 => 100*1/7
    assert sens[0.20].matched_count == 2
    assert sens[0.20].correct_class_count == 1
    # At 0.35m: all 3 in w1 match; C=2 (sand + granite), N=4, F=5-3=2 => 100*2/6 = 33.3333
    assert sens[0.35].matched_count == 3
    assert sens[0.35].correct_class_count == 2
    assert sens[0.35].extra_count == 2
    assert sens[0.35].accuracy == pytest.approx(33.3333, rel=1e-3)
    assert sens[0.35].case_recall == pytest.approx(50.0)


def test_score_ore_intervals() -> None:
    expected = {
        "7321": [(89.25, 90.45, "gte_0_01")],
        "7350": [(65.65, 66.25, "below_0_01")],
    }
    predicted = {
        "7321": [(89.10, 90.30, "gte_0_01")],
        "7350": [(65.60, 66.20, "gte_0_01")],  # wrong grade
    }
    m = score_ore_intervals(expected, predicted, tolerance_m=0.35)
    assert m.matched_count == 2
    assert m.correct_grade_count == 1
    assert m.extra_count == 0
    assert m.accuracy == pytest.approx(50.0)
