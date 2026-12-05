"""Legend manifest parsing and visual pattern classification for lithology and ore."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from math import sqrt
from typing import Any

import numpy as np
from PIL import Image

from ..contracts import ClassObservation, OreGrade, Roi

_ORE_CAPTION_RE = re.compile(
    r"^(>=|≥|<|не\s+менее|менее|до|ниже|от)\s*(\d+(?:[.,]\d+)?)\s*%?$",
    re.IGNORECASE,
)
_ORE_SUFFIX_RE = re.compile(
    r"^(\d+(?:[.,]\d+)?)\s*%?\s*(и\s+более|и\s+выше)$",
    re.IGNORECASE,
)

_MIN_SAMPLE_EDGE = 8
_MAX_SAMPLE_EDGE = 256
_DIRECTION_BINS = 8
_MIN_EDGE_MAGNITUDE = 16.0
_MIN_HATCH_EDGE_FRACTION = 0.02
_COLOR_SCALE = 0.12
_REPETITION_LAGS = np.arange(2, 18)
_REPETITION_SCALES = (0.875, 1.0, 1.125)
_RECOGNIZED_DISTANCE = 0.65
_CANDIDATE_DISTANCE = 1.00
_MATCH_MARGIN = 0.18


def normalize_ore_grade(caption: str) -> OreGrade | None:
    """Normalize a canonical ore grade or explicit Russian/symbol cutoff caption around 0.01%."""
    cleaned = " ".join(caption.strip().casefold().split())
    if cleaned == "below_0_01":
        return "below_0_01"
    if cleaned == "gte_0_01":
        return "gte_0_01"

    m_prefix = _ORE_CAPTION_RE.fullmatch(cleaned)
    if m_prefix is not None:
        op, num_str = m_prefix.group(1), m_prefix.group(2)
        try:
            if Decimal(num_str.replace(",", ".")) != Decimal("0.01"):
                return None
        except InvalidOperation:
            return None
        return "below_0_01" if op in {"<", "менее", "до", "ниже"} else "gte_0_01"

    m_suffix = _ORE_SUFFIX_RE.fullmatch(cleaned)
    if m_suffix is not None:
        try:
            if Decimal(m_suffix.group(1).replace(",", ".")) != Decimal("0.01"):
                return None
        except InvalidOperation:
            return None
        return "gte_0_01"

    return None


def _resize_bounded(image: Image.Image) -> Image.Image:
    rgb = image.convert("RGB")
    w, h = rgb.size
    max_edge = max(w, h)
    if max_edge > _MAX_SAMPLE_EDGE:
        scale = _MAX_SAMPLE_EDGE / float(max_edge)
        rgb = rgb.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.BILINEAR)
    return rgb


def _stroke_repetition(gray: np.ndarray) -> np.ndarray | None:
    if min(gray.shape) < 2 * int(_REPETITION_LAGS[-1]):
        return None
    ink = np.abs(gray - float(np.median(gray))) >= _MIN_EDGE_MAGNITUDE
    axes: list[list[float]] = []
    for mask in (ink, ink.T):
        row_corr: list[float] = []
        for lag in _REPETITION_LAGS:
            left = mask[:, :-lag]
            right = mask[:, lag:]
            denom = sqrt(float(left.mean()) * float(right.mean()))
            row_corr.append(float((left & right).mean()) / denom if denom > 0.0 else 0.0)
        axes.append(row_corr)
    return np.asarray(axes, dtype=np.float32)


@dataclass(frozen=True)
class PatternDescriptor:
    """Visual features capturing color, hatch orientation, ink density, and stroke periodicity."""

    median_rgb: np.ndarray
    bg_rgb: np.ndarray
    ink_fraction: float
    edge_fraction: float
    orientation_hist: np.ndarray
    repetition: np.ndarray | None


def extract_pattern_descriptor(image: Image.Image) -> PatternDescriptor | None:
    """Extract normalized pattern features from a swatch or crop; returns None if too small."""
    w, h = image.size
    if min(w, h) < _MIN_SAMPLE_EDGE:
        return None

    rgb_img = _resize_bounded(image)
    arr = np.asarray(rgb_img, dtype=np.float32)
    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    median_rgb = np.median(arr.reshape(-1, 3), axis=0)
    bg_rgb = np.percentile(arr.reshape(-1, 3), 75, axis=0)

    med_gray = float(np.median(gray))
    ink_fraction = float(np.mean(np.abs(gray - med_gray) >= _MIN_EDGE_MAGNITUDE))

    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = (gray[:, 2:] - gray[:, :-2]) * 0.5
    gy[1:-1, :] = (gray[2:, :] - gray[:-2, :]) * 0.5
    mag = np.hypot(gx, gy)
    strong = mag >= _MIN_EDGE_MAGNITUDE
    edge_fraction = float(np.mean(strong))

    hist = np.zeros(_DIRECTION_BINS, dtype=np.float32)
    if edge_fraction >= _MIN_HATCH_EDGE_FRACTION:
        angles = np.mod(np.arctan2(gy[strong], gx[strong]), np.pi)
        bins = np.floor(angles / np.pi * _DIRECTION_BINS).astype(int) % _DIRECTION_BINS
        weights = mag[strong]
        np.add.at(hist, bins, weights)
        total_w = float(hist.sum())
        if total_w > 0.0:
            hist /= total_w

    repetition = _stroke_repetition(gray)
    return PatternDescriptor(
        median_rgb=median_rgb,
        bg_rgb=bg_rgb,
        ink_fraction=ink_fraction,
        edge_fraction=edge_fraction,
        orientation_hist=hist,
        repetition=repetition,
    )


def _descriptor_distance(crop_desc: PatternDescriptor, crop_img: Image.Image, tmpl_desc: PatternDescriptor) -> float:
    color_diff = float(np.linalg.norm(crop_desc.median_rgb - tmpl_desc.median_rgb)) / 255.0
    bg_diff = float(np.linalg.norm(crop_desc.bg_rgb - tmpl_desc.bg_rgb)) / 255.0
    color_term = (0.55 * color_diff + 0.45 * bg_diff) / _COLOR_SCALE

    ink_term = abs(crop_desc.ink_fraction - tmpl_desc.ink_fraction) * 2.5
    edge_diff = abs(crop_desc.edge_fraction - tmpl_desc.edge_fraction) * 1.5

    if crop_desc.edge_fraction >= _MIN_HATCH_EDGE_FRACTION and tmpl_desc.edge_fraction >= _MIN_HATCH_EDGE_FRACTION:
        orient_term = float(np.sum(np.abs(crop_desc.orientation_hist - tmpl_desc.orientation_hist))) * 0.55
    elif crop_desc.edge_fraction < _MIN_HATCH_EDGE_FRACTION and tmpl_desc.edge_fraction < _MIN_HATCH_EDGE_FRACTION:
        orient_term = 0.0
    else:
        orient_term = 0.65

    rep_term = 0.0
    if tmpl_desc.repetition is not None and crop_desc.repetition is not None:
        best_rep = float("inf")
        rgb_crop = _resize_bounded(crop_img)
        w, h = rgb_crop.size
        for scale in _REPETITION_SCALES:
            if scale == 1.0:
                rep = crop_desc.repetition
            else:
                sw, sh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
                scaled_arr = np.asarray(rgb_crop.resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.float32)
                scaled_gray = 0.299 * scaled_arr[:, :, 0] + 0.587 * scaled_arr[:, :, 1] + 0.114 * scaled_arr[:, :, 2]
                rep = _stroke_repetition(scaled_gray)
            if rep is None:
                continue
            d_direct = float(np.mean(np.abs(rep[:, 1:-2] - tmpl_desc.repetition[:, 1:-2])))
            best_rep = min(best_rep, d_direct)
        if best_rep != float("inf"):
            rep_term = best_rep * 1.25

    return 0.42 * color_term + 0.22 * orient_term + 0.16 * ink_term + 0.08 * edge_diff + 0.12 * rep_term


@dataclass(frozen=True)
class _LithologyTemplate:
    lithology_class_id: str
    label: str
    legend_ref: str
    descriptor: PatternDescriptor


@dataclass(frozen=True)
class _OreTemplate:
    ore_grade: OreGrade
    legend_ref: str
    descriptor: PatternDescriptor


class LegendCatalog:
    """In-memory catalog of legend pattern templates supporting lithology and ore classification."""

    def __init__(
        self,
        lithology_templates: list[_LithologyTemplate],
        ore_templates: list[_OreTemplate],
    ) -> None:
        self._lithology = list(lithology_templates)
        self._ore = list(ore_templates)

    @property
    def lithology_class_ids(self) -> list[str]:
        return [item.lithology_class_id for item in self._lithology]

    @property
    def legend_refs(self) -> dict[str, str]:
        return {item.lithology_class_id: item.legend_ref for item in self._lithology}

    @classmethod
    def from_manifest(
        cls,
        manifest: Mapping[str, Any],
        samples: Mapping[str, Image.Image],
        *,
        require_all_samples: bool = True,
    ) -> LegendCatalog:
        """Build a LegendCatalog from a version-1 manifest dict and swatch images keyed by legend_ref."""
        if manifest.get("version") != 1:
            raise ValueError("Поддерживается только версия каталога легенды 1")

        seen_refs: dict[str, str] = {}
        lithology_templates: list[_LithologyTemplate] = []
        for entry in manifest.get("entries", []):
            class_id = str(entry["lithology_class_id"]).strip()
            label = str(entry.get("label") or class_id).strip()
            legend_ref = str(entry["legend_ref"]).strip()
            if not class_id or not legend_ref:
                raise ValueError("Запись легенды должна содержать lithology_class_id и legend_ref")
            if legend_ref in seen_refs and seen_refs[legend_ref] != f"lith:{class_id}":
                raise ValueError(f"Конфликт привязки legend_ref: {legend_ref}")
            seen_refs[legend_ref] = f"lith:{class_id}"

            sample_img = samples.get(legend_ref)
            if sample_img is None:
                if require_all_samples:
                    raise ValueError(f"Отсутствует образец легенды для {legend_ref}")
                continue
            desc = extract_pattern_descriptor(sample_img)
            if desc is None:
                raise ValueError(f"Образец легенды {legend_ref} меньше минимального размера {_MIN_SAMPLE_EDGE}px")
            lithology_templates.append(_LithologyTemplate(class_id, label, legend_ref, desc))

        ore_templates: list[_OreTemplate] = []
        for sym in manifest.get("ore_symbols", []):
            legend_ref = str(sym["legend_ref"]).strip()
            raw_grade = str(sym["grade"])
            grade = normalize_ore_grade(raw_grade)
            if grade is None:
                raise ValueError(f"Недопустимая категория оруднения в легенде: {raw_grade!r}")
            if legend_ref in seen_refs and seen_refs[legend_ref] != f"ore:{grade}":
                raise ValueError(f"Конфликт привязки legend_ref: {legend_ref}")
            seen_refs[legend_ref] = f"ore:{grade}"

            sample_img = samples.get(legend_ref)
            if sample_img is None:
                if require_all_samples:
                    raise ValueError(f"Отсутствует образец рудного знака для {legend_ref}")
                continue
            desc = extract_pattern_descriptor(sample_img)
            if desc is None:
                raise ValueError(f"Образец рудного знака {legend_ref} меньше минимального размера {_MIN_SAMPLE_EDGE}px")
            ore_templates.append(_OreTemplate(grade, legend_ref, desc))

        return cls(lithology_templates, ore_templates)

    def classify(self, crop: Image.Image, roi: Roi) -> ClassObservation:
        """Classify a lithology_pattern or ore_pattern ROI against registered templates."""
        crop_desc = extract_pattern_descriptor(crop)
        if crop_desc is None:
            return ClassObservation(roi_id=roi.roi_id, status="unknown")

        if roi.role == "lithology_pattern":
            candidates = [(t.lithology_class_id, None, t.legend_ref, _descriptor_distance(crop_desc, crop, t.descriptor)) for t in self._lithology]
        elif roi.role == "ore_pattern":
            candidates = [(None, t.ore_grade, t.legend_ref, _descriptor_distance(crop_desc, crop, t.descriptor)) for t in self._ore]
        else:
            return ClassObservation(roi_id=roi.roi_id, status="unknown")

        if not candidates:
            return ClassObservation(roi_id=roi.roi_id, status="unknown")

        candidates.sort(key=lambda row: row[3])
        best_class, best_grade, best_ref, best_dist = candidates[0]
        second_dist = candidates[1][3] if len(candidates) > 1 else float("inf")

        if best_dist > _CANDIDATE_DISTANCE:
            return ClassObservation(roi_id=roi.roi_id, status="unknown")

        if best_dist <= _RECOGNIZED_DISTANCE and (second_dist - best_dist) >= _MATCH_MARGIN:
            status = "recognized"
        else:
            status = "candidate"

        return ClassObservation(
            roi_id=roi.roi_id,
            status=status,
            lithology_class_id=best_class,
            ore_grade=best_grade,
            legend_ref=best_ref,
        )
