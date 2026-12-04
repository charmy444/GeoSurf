"""Inspect overlapping raster windows around a borehole for returns and short marks."""

import cv2
import numpy as np

from .prototype import _axis_x, _runs


def _stroke_width(image, rows, chord):
    """Median dark neutral width near the shaft, measured in original pixels."""
    half = max(4, round(len(rows) * 0.009))
    x = chord[:, None] + np.arange(-half, half + 1)
    probe = image[rows[:, None], x.clip(0, image.shape[1] - 1)]
    ink = (cv2.cvtColor(probe, cv2.COLOR_BGR2GRAY) < 125) & (np.ptp(probe, axis=2) < 53)
    counts = (ink & (x >= 0) & (x < image.shape[1])).sum(axis=1)
    widths = counts[(counts > 0) & (counts <= half)]
    return max(1, round(float(np.median(widths)))) if widths.size else 1


def _short_marks(gray, chroma, distances, valid, rows, chord, radius):
    # Median down each narrow shaft-aligned column removes stationary shaft ink
    # and preserves short lateral strokes. Consecutive windows overlap in y.
    half_window = 4 * radius
    padded = np.pad(gray, ((half_window, half_window), (0, 0)), mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * half_window + 1, axis=0)
    contrast = np.median(windows, axis=-1).astype("float32") - gray
    colored = cv2.dilate((chroma > 48).astype("uint8"), np.ones((3, 3), "uint8"))
    contrast[colored > 0] = 0
    aperture = (distances >= 2) & (distances <= radius) & valid
    strength = np.maximum(contrast - 70, 0) / 130
    ink = (strength > 0.1) & aperture
    weights = (strength * aperture / (1 + distances / radius * 1.25)).sum(axis=1)
    marks = []
    for lo, hi in _runs(ink.any(axis=1)):
        if lo < radius or hi > len(rows) - radius or hi - lo > 7 * radius:
            continue
        if ink[lo:hi].sum() < 3 or weights[lo:hi].max() < 0.45:
            continue
        index = lo + int(round(np.average(np.arange(hi - lo), weights=weights[lo:hi])))
        marks.append((int(chord[index]), int(rows[index])))
    return marks


def _continuation_slopes(image, row, x, direction, radius):
    """Trace each possible continuation through two consecutive opposite-side tiles."""
    steps = np.arange(max(3, radius - 1), 7 * radius)
    slopes = np.linspace(-0.6, 0.6, 49)
    xx = x + direction * steps
    yy = row + np.rint(slopes[:, None] * steps).astype(int)
    valid = (xx >= 0) & (xx < image.shape[1]) & (yy >= 0) & (yy < image.shape[0])
    pixels = image[yy.clip(0, image.shape[0] - 1), xx.clip(0, image.shape[1] - 1)]
    ink = valid & (np.ptp(pixels, axis=2) < 45) & (cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY) < 196)
    near, far = np.array_split(ink, 2, axis=1)
    supported = (near.mean(axis=1) >= 0.2) & (far.mean(axis=1) >= 0.2) & (ink.mean(axis=1) >= 0.4)
    return slopes[supported]


def _return_crossings(image, rows, center, chord, radius, stroke):
    """Two separate crossings of a connected stroke turning back on one side."""
    span = 8 * radius
    candidates = []
    for side in (-1, 1):
        across = np.arange(max(2, (stroke + 1) // 2 + 1), span + 1)
        x = center[:, None] + side * across
        tile = image[rows[:, None], x.clip(0, image.shape[1] - 1)]
        ink = (np.ptp(tile, axis=2) < 45) & (cv2.cvtColor(tile, cv2.COLOR_BGR2GRAY) < 196)
        ink &= (x >= 0) & (x < image.shape[1])
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink.astype("uint8"), connectivity=8)
        for label in np.unique(labels[:, 0]):
            if not label:
                continue
            _, _, width, height, _ = stats[label]
            if width < radius or height > 2 * span:
                continue
            ends = [(a + b - 1) / 2 for a, b in _runs(labels[:, 0] == label) if b - a <= radius]
            for a, b in zip(ends, ends[1:]):
                if not (stroke <= b - a <= span and radius <= a < b < len(rows) - radius):
                    continue
                first, last = round(a), round(b)
                upper = _continuation_slopes(image, rows[first], chord[first], -side, radius)
                lower = _continuation_slopes(image, rows[last], chord[last], -side, radius)
                # Beyond the turn we expect two continuing, separate limbs.
                # A hatch meeting a thick bed boundary can otherwise imitate a fold.
                if not upper.size or not lower.size or upper.min() > lower.max():
                    continue
                for index in (first, last):
                    candidates.append((int(chord[index]), int(rows[index])))
    return candidates


def shaft_features(image, top, bottom):
    """Return pairs of crossing points, short nearby graphic marks and stroke width."""
    if bottom[1] - top[1] < 12:
        return [], [], 1
    rows = np.arange(top[1], bottom[1] + 1)
    chord = np.rint(_axis_x(top, bottom, rows)).astype(int)
    stroke = _stroke_width(image, rows, chord)
    radius = 2 * stroke + 1
    offsets = np.arange(-3 * radius, 3 * radius + 1)
    x = chord[:, None] + offsets
    strip = image[rows[:, None], x.clip(0, image.shape[1] - 1)]
    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    chroma = np.ptp(strip, axis=2)
    dark = ((gray < 132) & (chroma < 65)).astype("float32")
    valid = (x >= 0) & (x < image.shape[1])
    continuity = cv2.blur(dark * valid, (1, 4 * radius - 1))
    continuity -= np.abs(offsets)[None, :] * 0.02
    near = abs(offsets) <= radius + 2
    displacement = offsets[near][np.argmax(continuity[:, near], axis=1)]
    distances = abs(offsets[None, :] - displacement[:, None])
    marks = _short_marks(gray, chroma, distances, valid, rows, chord, radius)
    returns = _return_crossings(image, rows, chord + displacement, chord, radius, stroke)
    return returns, marks, stroke
