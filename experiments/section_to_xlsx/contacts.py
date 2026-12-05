"""Find contact hypotheses from short, near-horizontal raster strokes."""

import math

import numpy as np

from geometry import Candidate

WINDOWS_PX = (20, 40)
LEFT_MARGIN_PX = 4
MAX_SLOPE = 0.45
RIDGE_K_PX = 3
PEAK_SEPARATION_PX = 3


def _neutral_darkness(image):
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
    dark = 1 - rgb.mean(axis=2)
    dark[np.ptp(rgb, axis=2) >= 0.12] = 0
    return dark


def _guide_rows(image, y_start, y_stop):
    # A horizontal horizon can span the whole profile, even outside the local crop.
    dark = _neutral_darkness(image.crop((0, y_start - 1, image.width, y_stop + 1)))
    spans = (dark > 0.18).mean(axis=1) > 0.40
    return spans[:-2] | spans[1:-1] | spans[2:]


def _peaks(scores, min_score, guides):
    below = np.r_[False, scores[1:] >= scores[:-1]]
    above = np.r_[scores[:-1] >= scores[1:], False]
    peaks = np.flatnonzero(below & above & (scores > min_score))
    selected = []
    for index in sorted(peaks, key=lambda position: scores[position], reverse=True):
        if all(
            abs(index - other) > PEAK_SEPARATION_PX or guides[index] != guides[other]
            for other in selected
        ):
            selected.append(index)
    return sorted(selected)


def contact_candidates(
    image, *, x, y_collar, y_bottom, collar_elevation_m, total_depth_m,
    x_bottom=None, min_score=0.18,
):
    """Propose layer-contact points near a calibrated shaft.

    The windows and thresholds are experimental. A guide-like stroke remains
    in the result for review; neither kind of candidate is a confirmed layer.
    """
    x_bottom = x if x_bottom is None else x_bottom
    if not all(isinstance(value, (int, np.integer)) for value in (x, x_bottom, y_collar, y_bottom)):
        raise ValueError("Well coordinates must be integer pixels")
    if not (
        0 <= y_collar < y_bottom < image.height
        and 0 <= x < image.width and 0 <= x_bottom < image.width
        and math.isfinite(total_depth_m) and total_depth_m > 0
        and math.isfinite(collar_elevation_m) and 0 < min_score < 1
    ):
        raise ValueError("Invalid well calibration or contact threshold")

    y_start, y_stop = y_collar + 10, y_bottom - 4
    min_x = min(x, x_bottom)
    usable_windows = [width for width in WINDOWS_PX if min_x >= width + LEFT_MARGIN_PX - 1]
    if y_stop - y_start < 3 or not usable_windows:
        return []

    y = np.arange(y_start, y_stop)
    shaft = np.rint(x + (x_bottom - x) * ((y - y_collar) / (y_bottom - y_collar))).astype(int)
    left = min_x - (max(usable_windows) + LEFT_MARGIN_PX - 1)
    right = max(x, x_bottom) + 1
    pad = math.ceil((max(usable_windows) + LEFT_MARGIN_PX) * MAX_SLOPE) + RIDGE_K_PX + 1
    top, bottom = max(0, y_start - pad), min(image.height, y_stop + pad)
    dark = _neutral_darkness(image.crop((left, top, right, bottom)))
    ridge = np.maximum(0, dark[3:-3] - (dark[:-6] + dark[6:]) * 0.5)

    scores = np.zeros(len(y))
    for width in usable_windows:
        # Ignore the shaft ink itself, then probe increasingly tilted lines.
        offsets = -np.arange(LEFT_MARGIN_PX, LEFT_MARGIN_PX + width)
        columns = shaft[:, None] + offsets - left
        for slope in np.arange(-MAX_SLOPE, MAX_SLOPE + 0.001, 0.025):
            rows = y[:, None] + np.rint(offsets * slope).astype(int) - top - RIDGE_K_PX
            samples = ridge[np.clip(rows, 0, len(ridge) - 1), columns]
            block_scores = np.sort(samples.reshape(len(y), 4, -1).mean(axis=2), axis=1)
            # One dark symbol or a short isolated hatch cannot dominate the score.
            support = np.where(block_scores[:, 1] > 0.025, block_scores[:, :3].mean(axis=1), 0)
            np.maximum(scores, support, out=scores)

    guides = _guide_rows(image, y_start, y_stop)
    metres_per_pixel = total_depth_m / (y_bottom - y_collar)
    return [
        Candidate(
            y_pixel=int(y[index]),
            elevation_m=round(collar_elevation_m - (int(y[index]) - y_collar) * metres_per_pixel, 2),
            strength=round(float(scores[index]), 2),
            horizon_like=bool(guides[index]),
        )
        for index in _peaks(scores, min_score, guides)
    ]
