from __future__ import annotations

from geosurf.contracts import RectPx, Roi
from geosurf.recognition import (
    STARTER_LITHOLOGY_SPECS,
    STARTER_ORE_SPECS,
    build_starter_catalog,
    evaluate_class_coverage,
    jury_class_rubric_points,
    render_pattern_swatch,
)


def test_starter_catalog_confirms_all_30_lithology_classes_and_both_ore_grades() -> None:
    catalog, manifest, positive_samples = build_starter_catalog()
    assert len(STARTER_LITHOLOGY_SPECS) == 30
    assert len({spec.lithology_class_id for spec in STARTER_LITHOLOGY_SPECS}) == 30
    assert len(manifest["entries"]) == 30

    report = evaluate_class_coverage(catalog, positive_samples)
    assert report.declared_classes == 30
    assert report.failed_ids == ()
    assert report.confirmed_classes == 30
    assert report.rubric_points == 5

    for spec in STARTER_ORE_SPECS:
        crop = render_pattern_swatch(
            spec.bg_rgb,
            spec.fg_rgb,
            mode=spec.pattern_mode,
            step=spec.step,
            offset=(2, 3),
        )
        obs = catalog.classify(
            crop,
            Roi(roi_id=f"ore_{spec.grade}", profile_id="p1", rect_px=RectPx(x=0, y=0, width=72, height=72), role="ore_pattern"),
        )
        assert obs.status == "recognized"
        assert obs.ore_grade == spec.grade
        assert obs.legend_ref == spec.legend_ref


def test_jury_class_rubric_points_boundaries() -> None:
    expected = {
        0: 0,
        9: 0,
        10: 1,
        14: 1,
        15: 2,
        19: 2,
        20: 3,
        24: 3,
        25: 4,
        29: 4,
        30: 5,
        35: 5,
    }
    for count, pts in expected.items():
        assert jury_class_rubric_points(count) == pts


def test_foreign_pattern_not_falsely_confirmed() -> None:
    catalog, _, _ = build_starter_catalog()
    foreign = render_pattern_swatch((15, 250, 120), (0, 0, 0), mode="solid", offset=(0, 0))
    obs = catalog.classify(
        foreign,
        Roi(roi_id="foreign", profile_id="p1", rect_px=RectPx(x=0, y=0, width=72, height=72), role="lithology_pattern"),
    )
    assert obs.status == "unknown"
    assert obs.lithology_class_id is None
