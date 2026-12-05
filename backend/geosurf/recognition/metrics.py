"""Reproducible evaluation metrics for OCR, lithology, and ore intervals."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image

from ..contracts import RectPx, Roi
from .legend import LegendCatalog

_SPACE_BETWEEN_DIGITS_RE = re.compile(r"(?<=\d)\s+(?=\d)")


def normalize_ocr_metric_value(value: str | None) -> str:
    """Normalize decimal separator and spacing while preserving sign and leading zeros."""
    if value is None:
        return ""
    cleaned = " ".join(str(value).strip().split())
    cleaned = cleaned.replace(",", ".").replace("−", "-").replace("–", "-").replace("—", "-")
    return _SPACE_BETWEEN_DIGITS_RE.sub("", cleaned)


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


@dataclass(frozen=True)
class OcrMetric:
    """Character and field-level OCR evaluation summary per TESTING.md."""

    accuracy: float | None
    total_chars: int
    edit_errors: int
    exact_fields: int
    total_fields: int
    matched_fields: int


def score_ocr(
    expected: Mapping[str, str | None],
    predicted: Mapping[str, str | None],
) -> OcrMetric:
    """Compute A_ocr = 100% * (1 - (S+D+I)/N) across aligned field keys."""
    keys = set(expected.keys()) | set(predicted.keys())
    total_chars = 0
    edit_errors = 0
    exact_fields = 0
    matched_fields = 0
    total_fields = len(expected)

    for key in sorted(keys):
        exp_norm = normalize_ocr_metric_value(expected.get(key))
        pred_norm = normalize_ocr_metric_value(predicted.get(key))
        total_chars += len(exp_norm)
        edit_errors += _levenshtein(exp_norm, pred_norm)
        if key in expected:
            if key in predicted and predicted[key] is not None and pred_norm != "":
                matched_fields += 1
            if exp_norm == pred_norm:
                exact_fields += 1

    accuracy = None if total_chars == 0 else round(100.0 * (1.0 - edit_errors / total_chars), 4)
    return OcrMetric(
        accuracy=accuracy,
        total_chars=total_chars,
        edit_errors=edit_errors,
        exact_fields=exact_fields,
        total_fields=total_fields,
        matched_fields=matched_fields,
    )


@dataclass(frozen=True)
class LithologyMetric:
    """Lithology matching and accuracy metrics per TESTING.md."""

    accuracy: float | None
    case_recall: float | None
    matched_class_accuracy: float | None
    detection_recall: float | None
    expected_count: int
    predicted_count: int
    matched_count: int
    correct_class_count: int
    extra_count: int
    mean_error_m: float | None


def _coerce_layer_pair(item: Any) -> tuple[float | None, str | None]:
    if isinstance(item, Mapping):
        bot_field = item.get("bottom_elevation_m")
        cls_field = item.get("lithology_class_id")
        bot_val = bot_field.get("value") if isinstance(bot_field, Mapping) else bot_field
        cls_val = cls_field.get("value") if isinstance(cls_field, Mapping) else cls_field
        return (None if bot_val is None else float(bot_val), None if cls_val is None else str(cls_val))
    bot_val, cls_val = item
    return (None if bot_val is None else float(bot_val), None if cls_val is None else str(cls_val))


def _match_ordered_positions(
    exp_vals: Sequence[float | None],
    pred_vals: Sequence[float | None],
    tolerance_m: float,
) -> list[tuple[int, int, float]]:
    """Optimal monotone (top-down) 1-to-1 matching maximizing pairs within tolerance, then min error."""
    n = len(exp_vals)
    m = len(pred_vals)
    # dp[i][j] = (max_pairs, -total_err) for suffixes exp_vals[i:], pred_vals[j:]
    dp: list[list[tuple[int, float]]] = [[(0, 0.0)] * (m + 1) for _ in range(n + 1)]
    choice: list[list[int]] = [[0] * (m + 1) for _ in range(n + 1)]  # 0=skip_exp, 1=skip_pred, 2=match

    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best = dp[i + 1][j]
            act = 0
            if dp[i][j + 1] > best:
                best = dp[i][j + 1]
                act = 1
            ev = exp_vals[i]
            pv = pred_vals[j]
            if ev is not None and pv is not None:
                err = abs(ev - pv)
                if err <= tolerance_m + 1e-9:
                    cand = (dp[i + 1][j + 1][0] + 1, dp[i + 1][j + 1][1] - err)
                    if cand > best:
                        best = cand
                        act = 2
            dp[i][j] = best
            choice[i][j] = act

    matches: list[tuple[int, int, float]] = []
    i, j = 0, 0
    while i < n and j < m:
        act = choice[i][j]
        if act == 2:
            ev = exp_vals[i]
            pv = pred_vals[j]
            assert ev is not None and pv is not None
            matches.append((i, j, abs(ev - pv)))
            i += 1
            j += 1
        elif act == 0:
            i += 1
        else:
            j += 1
    return matches


def score_lithology(
    expected: Mapping[str, Sequence[Any]],
    predicted: Mapping[str, Sequence[Any]],
    tolerance_m: float = 0.35,
) -> LithologyMetric:
    """Evaluate A_lith = 100% * C / (N + F) across wells using top-down elevation matching."""
    if tolerance_m < 0:
        raise ValueError("tolerance_m must be nonnegative")

    well_keys = sorted(set(expected.keys()) | set(predicted.keys()))
    expected_count = 0
    predicted_count = 0
    matched_count = 0
    correct_class_count = 0
    total_err = 0.0

    for wk in well_keys:
        exp_layers = [_coerce_layer_pair(x) for x in expected.get(wk, ())]
        pred_layers = [_coerce_layer_pair(x) for x in predicted.get(wk, ())]
        expected_count += len(exp_layers)
        predicted_count += len(pred_layers)

        matches = _match_ordered_positions(
            [p[0] for p in exp_layers],
            [p[0] for p in pred_layers],
            tolerance_m,
        )
        matched_count += len(matches)
        for ei, pi, err in matches:
            total_err += err
            if exp_layers[ei][1] is not None and exp_layers[ei][1] == pred_layers[pi][1]:
                correct_class_count += 1

    extra_count = predicted_count - matched_count
    denom = expected_count + extra_count
    accuracy = None if denom == 0 else round(100.0 * correct_class_count / denom, 4)
    case_recall = None if expected_count == 0 else round(100.0 * correct_class_count / expected_count, 4)
    matched_class_acc = None if matched_count == 0 else round(100.0 * correct_class_count / matched_count, 4)
    detection_recall = None if expected_count == 0 else round(100.0 * matched_count / expected_count, 4)
    mean_err = None if matched_count == 0 else round(total_err / matched_count, 4)

    return LithologyMetric(
        accuracy=accuracy,
        case_recall=case_recall,
        matched_class_accuracy=matched_class_acc,
        detection_recall=detection_recall,
        expected_count=expected_count,
        predicted_count=predicted_count,
        matched_count=matched_count,
        correct_class_count=correct_class_count,
        extra_count=extra_count,
        mean_error_m=mean_err,
    )


def score_lithology_sensitivity(
    expected: Mapping[str, Sequence[Any]],
    predicted: Mapping[str, Sequence[Any]],
    tolerances: Iterable[float] = (0.20, 0.35, 0.50),
) -> dict[float, LithologyMetric]:
    """Compute lithology metrics across multiple tolerance thresholds per TESTING.md."""
    return {float(tol): score_lithology(expected, predicted, tolerance_m=float(tol)) for tol in tolerances}


@dataclass(frozen=True)
class OreMetric:
    """Ore interval extraction and grade accuracy metrics."""

    accuracy: float | None
    expected_count: int
    predicted_count: int
    matched_count: int
    correct_grade_count: int
    extra_count: int
    mean_endpoint_error_m: float | None


def _coerce_ore_tuple(item: Any) -> tuple[float | None, float | None, str | None]:
    if isinstance(item, Mapping):
        t_f = item.get("top_depth_m")
        b_f = item.get("bottom_depth_m")
        g_f = item.get("grade")
        t_v = t_f.get("value") if isinstance(t_f, Mapping) else t_f
        b_v = b_f.get("value") if isinstance(b_f, Mapping) else b_f
        g_v = g_f.get("value") if isinstance(g_f, Mapping) else g_f
        return (
            None if t_v is None else float(t_v),
            None if b_v is None else float(b_v),
            None if g_v is None else str(g_v),
        )
    t_v, b_v, g_v = item
    return (
        None if t_v is None else float(t_v),
        None if b_v is None else float(b_v),
        None if g_v is None else str(g_v),
    )


def score_ore_intervals(
    expected: Mapping[str, Sequence[Any]],
    predicted: Mapping[str, Sequence[Any]],
    tolerance_m: float = 0.35,
) -> OreMetric:
    """Match ore intervals top-down within tolerance on both top and bottom depths."""
    if tolerance_m < 0:
        raise ValueError("tolerance_m must be nonnegative")

    well_keys = sorted(set(expected.keys()) | set(predicted.keys()))
    expected_count = 0
    predicted_count = 0
    matched_count = 0
    correct_grade_count = 0
    total_err = 0.0

    for wk in well_keys:
        exp_ivs = [_coerce_ore_tuple(x) for x in expected.get(wk, ())]
        pred_ivs = [_coerce_ore_tuple(x) for x in predicted.get(wk, ())]
        expected_count += len(exp_ivs)
        predicted_count += len(pred_ivs)

        n, m = len(exp_ivs), len(pred_ivs)
        dp: list[list[tuple[int, float]]] = [[(0, 0.0)] * (m + 1) for _ in range(n + 1)]
        choice: list[list[int]] = [[0] * (m + 1) for _ in range(n + 1)]
        for i in range(n - 1, -1, -1):
            for j in range(m - 1, -1, -1):
                best = dp[i + 1][j]
                act = 0
                if dp[i][j + 1] > best:
                    best = dp[i][j + 1]
                    act = 1
                et, eb, _ = exp_ivs[i]
                pt, pb, _ = pred_ivs[j]
                if et is not None and eb is not None and pt is not None and pb is not None:
                    e_top, e_bot = abs(et - pt), abs(eb - pb)
                    if e_top <= tolerance_m + 1e-9 and e_bot <= tolerance_m + 1e-9:
                        cand = (dp[i + 1][j + 1][0] + 1, dp[i + 1][j + 1][1] - (e_top + e_bot))
                        if cand > best:
                            best = cand
                            act = 2
                dp[i][j] = best
                choice[i][j] = act

        i, j = 0, 0
        while i < n and j < m:
            act = choice[i][j]
            if act == 2:
                et, eb, eg = exp_ivs[i]
                pt, pb, pg = pred_ivs[j]
                assert et is not None and eb is not None and pt is not None and pb is not None
                matched_count += 1
                total_err += abs(et - pt) + abs(eb - pb)
                if eg is not None and eg == pg:
                    correct_grade_count += 1
                i += 1
                j += 1
            elif act == 0:
                i += 1
            else:
                j += 1

    extra_count = predicted_count - matched_count
    denom = expected_count + extra_count
    accuracy = None if denom == 0 else round(100.0 * correct_grade_count / denom, 4)
    mean_err = None if matched_count == 0 else round(total_err / (2 * matched_count), 4)
    return OreMetric(
        accuracy=accuracy,
        expected_count=expected_count,
        predicted_count=predicted_count,
        matched_count=matched_count,
        correct_grade_count=correct_grade_count,
        extra_count=extra_count,
        mean_endpoint_error_m=mean_err,
    )


def jury_class_rubric_points(confirmed_classes: int) -> int:
    """Map confirmed lithology class count to the jury rubric scale (0..5) from REQUIREMENTS.md."""
    if confirmed_classes < 10:
        return 0
    if confirmed_classes < 15:
        return 1
    if confirmed_classes < 20:
        return 2
    if confirmed_classes < 25:
        return 3
    if confirmed_classes < 30:
        return 4
    return 5


@dataclass(frozen=True)
class CoverageReport:
    """Class coverage verification summary over a LegendCatalog."""

    declared_classes: int
    confirmed_classes: int
    confirmed_ids: tuple[str, ...]
    failed_ids: tuple[str, ...]
    rubric_points: int


def evaluate_class_coverage(
    catalog: LegendCatalog,
    positive_samples: Mapping[str, Image.Image],
) -> CoverageReport:
    """Verify every declared lithology class has a legend_ref and passes a positive recognition check."""
    confirmed: list[str] = []
    failed: list[str] = []
    legend_refs = catalog.legend_refs

    for class_id in catalog.lithology_class_ids:
        expected_ref = legend_refs.get(class_id)
        sample_img = positive_samples.get(class_id)
        if not expected_ref or sample_img is None:
            failed.append(class_id)
            continue
        w, h = sample_img.size
        roi = Roi(
            roi_id=f"cov_{class_id}",
            profile_id="cov",
            rect_px=RectPx(x=0, y=0, width=max(1, w), height=max(1, h)),
            role="lithology_pattern",
        )
        obs = catalog.classify(sample_img, roi)
        if (
            obs.status == "recognized"
            and obs.lithology_class_id == class_id
            and obs.legend_ref == expected_ref
        ):
            confirmed.append(class_id)
        else:
            failed.append(class_id)

    return CoverageReport(
        declared_classes=len(catalog.lithology_class_ids),
        confirmed_classes=len(confirmed),
        confirmed_ids=tuple(confirmed),
        failed_ids=tuple(failed),
        rubric_points=jury_class_rubric_points(len(confirmed)),
    )
