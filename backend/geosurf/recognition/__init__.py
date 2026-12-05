"""Offline recognition, legend matching, validation, and metrics for GeoSurf."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import partial

from PIL import Image

from ..config import load_settings
from ..contracts import ClassObservation, RecognitionDraft, Roi
from .catalog import (
    STARTER_LITHOLOGY_SPECS,
    STARTER_ORE_SPECS,
    build_starter_catalog,
    render_pattern_swatch,
)
from .legend import LegendCatalog, normalize_ore_grade
from .metrics import (
    CoverageReport,
    LithologyMetric,
    OcrMetric,
    OreMetric,
    evaluate_class_coverage,
    jury_class_rubric_points,
    score_lithology,
    score_lithology_sensitivity,
    score_ocr,
    score_ore_intervals,
)
from .ocr import OcrError, TextReading, crop_roi, normalize_text_for_role, recognize_text, tesseract_tsv
from .validation import Finding, validate_result

_PATTERN_ROLES = {"lithology_pattern", "ore_pattern"}


def recognize(
    image: Image.Image,
    rois: Iterable[Roi],
    legend: LegendCatalog | None = None,
    *,
    read_tsv: Callable[[Image.Image], str] | None = None,
    on_text: Callable[[TextReading], None] | None = None,
) -> RecognitionDraft:
    """Run local text OCR and legend classification across geometry ROIs."""
    text_observations = []
    class_observations = []
    engine = read_tsv

    for roi in rois:
        if roi.role in _PATTERN_ROLES:
            crop, was_clipped = crop_roi(image, roi)
            observation = ClassObservation(roi_id=roi.roi_id, status="unknown")
            if legend is not None and crop is not None and not was_clipped:
                observation = legend.classify(crop, roi)
            class_observations.append(observation)
        else:
            if engine is None:
                engine = partial(tesseract_tsv, settings=load_settings())
            reading = recognize_text(image, roi, read_tsv=engine)
            text_observations.append(reading.observation)
            if on_text is not None:
                on_text(reading)

    return RecognitionDraft(
        text_observations=text_observations,
        class_observations=class_observations,
    )


__all__ = [
    "CoverageReport",
    "Finding",
    "LegendCatalog",
    "LithologyMetric",
    "OcrError",
    "OcrMetric",
    "OreMetric",
    "STARTER_LITHOLOGY_SPECS",
    "STARTER_ORE_SPECS",
    "TextReading",
    "build_starter_catalog",
    "crop_roi",
    "evaluate_class_coverage",
    "jury_class_rubric_points",
    "normalize_ore_grade",
    "normalize_text_for_role",
    "recognize",
    "recognize_text",
    "render_pattern_swatch",
    "score_lithology",
    "score_lithology_sensitivity",
    "score_ocr",
    "score_ore_intervals",
    "tesseract_tsv",
    "validate_result",
]
