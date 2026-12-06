"""Find borehole axis candidates across several profile bands on one sheet."""
from dataclasses import dataclass

import numpy as np

from .geometry import WellAxis, well_axis_candidates


@dataclass(frozen=True)
class AxisCandidate(WellAxis):
    origin: str
    weaker_side_ink: float
    stronger_side_blue: float
    review_reason: str | None = None


@dataclass(frozen=True)
class AxisScan:
    candidates: list[AxisCandidate]
    review: list[AxisCandidate]
    profile_bands: list[tuple[int, int]]


def _profile_bands(image):
    """Return original row ranges split at wide gaps between drawn areas."""
    preview = image.convert('L')
    preview.thumbnail((1000, 700))
    raster = np.asarray(preview)
    height, width = raster.shape
    if height < 25 or width < 32:
        return []
    centre = raster[:, int(width * .03):int(width * .97)]
    density = (centre < 245).mean(axis=1)
    smoothing = max(3, round(height * .022))
    density = np.convolve(density, np.ones(smoothing) / smoothing, mode='same')
    transitions = np.diff(np.r_[False, density < .024, False].astype(np.int8))
    nearby_before = round(height * .22)
    nearby_after = round(height * .30)
    cuts = [
        (int(start), int(end))
        for start, end in zip(np.flatnonzero(transitions > 0), np.flatnonzero(transitions < 0))
        if end - start >= height * .018
        and start >= height * .20 and end <= height * .81
        and density[max(start - nearby_before, 0):start].max(initial=0) >= .10
        and density[end:min(end + nearby_after, height)].max(initial=0) >= .10
    ]
    if not cuts:
        return []
    starts = [0, *(start for start, _ in cuts)]
    ends = [*(end for _, end in cuts), height]
    return [
        (round(start * image.height / height), round(end * image.height / height))
        for start, end in zip(starts, ends)
        if end - start >= height * .19
    ]


def _side_context(image, axis):
    margin = max(4, round(image.width * .028))
    clearance = max(1, round(image.width * .006))
    left = max(0, min(axis.x_start, axis.x_end) - margin)
    right = min(image.width, max(axis.x_start, axis.x_end) + margin)
    crop = image.crop((left, axis.y_start, right, axis.y_end)).convert('RGB')
    pixels = np.asarray(crop, dtype=np.int16)
    ys = np.arange(len(pixels))
    xs = np.rint(np.linspace(axis.x_start, axis.x_end, len(pixels), endpoint=False)).astype(int) - left
    offsets = np.arange(clearance, margin)
    ink_fractions = []
    blue_fractions = []
    for direction in (-1, 1):
        x_sample = xs[:, None] + direction * offsets
        inside = (x_sample >= 0) & (x_sample < crop.width)
        colors = pixels[ys[:, None], np.clip(x_sample, 0, crop.width - 1)]
        count = max(1, inside.sum())
        ink_fractions.append(((colors.mean(axis=2) < 230) & inside).sum() / count)
        blue_fractions.append((((colors[..., 2] - colors[..., 0]) > 25) & inside).sum() / count)
    return float(min(ink_fractions)), float(max(blue_fractions))


def _same_axis(left, right, width):
    start = max(left.y_start, right.y_start)
    end = min(left.y_end, right.y_end)
    if end <= start:
        return False
    short_length = min(left.y_end - left.y_start, right.y_end - right.y_start)
    if end - start < short_length * .45:
        return False

    def x_at(candidate, y):
        return (candidate.x_start
                + (candidate.x_end - candidate.x_start) * (y - candidate.y_start)
                / (candidate.y_end - candidate.y_start))

    midpoint = (start + end) / 2
    return abs(x_at(left, midpoint) - x_at(right, midpoint)) <= max(3, width * .010)


def detect_axes(image):
    """Search the full page plus inferred bands, retaining rejection evidence."""
    if image.width < 32 or image.height < 32:
        return AxisScan([], [], [])
    bands = _profile_bands(image)
    proposals = [(axis, 'whole_page') for axis in well_axis_candidates(image)]
    for start, end in bands:
        for axis in well_axis_candidates(image.crop((0, start, image.width, end))):
            proposals.append((
                WellAxis(axis.x_start, axis.y_start + start, axis.x_end, axis.y_end + start, axis.ink_fraction),
                'profile_band',
            ))
    candidates = []
    review = []
    for axis, origin in proposals:
        if any(_same_axis(axis, other, image.width) for other in candidates):
            continue
        weaker_ink, stronger_blue = _side_context(image, axis)
        reason = None
        if weaker_ink < .004:
            reason = 'blank_side'
        elif origin == 'profile_band' and stronger_blue < .0024:
            reason = 'insufficient_color_support'
        candidate = AxisCandidate(
            axis.x_start, axis.y_start, axis.x_end, axis.y_end, axis.ink_fraction,
            origin, round(weaker_ink, 5), round(stronger_blue, 5), reason,
        )
        (review if reason else candidates).append(candidate)
    candidates.sort(key=lambda axis: (axis.x_start, axis.y_start))
    return AxisScan(candidates, review, bands)
