"""Alternative raster evidence for turning and dashed geological contacts."""

import cv2 as cv
import numpy as np

from .prototype import _runs


def _arms(ink, cx, cy, side, reach):
    """Trace strokes starting just outside the shaft, retaining separate crossings."""
    guard = max(3, round(.055 * reach))
    dx = side * np.arange(guard, reach + 1)
    raw = np.ascontiguousarray(ink[:, cx + dx])
    # Bridge short interruptions from a log curve. Read the arm positions from
    # the original mask so the closing cannot create a new crossing at the shaft.
    gap = max(3, round(.055 * reach)) | 1
    joined = cv.morphologyEx(raw, cv.MORPH_CLOSE, np.ones((1, gap), np.uint8))
    _, labels, stats, _ = cv.connectedComponentsWithStats(joined, connectivity=8)
    arms = []
    for lo, hi in _runs(raw[:, 1]):
        if hi - lo > guard or abs((lo + hi - 1) / 2 - cy) > reach * .48:
            continue
        label = labels[lo, 1]
        width = stats[label, cv.CC_STAT_WIDTH]
        height = stats[label, cv.CC_STAT_HEIGHT]
        if width >= guard and height <= .65 * reach:
            arms.append(((lo + hi - 1) / 2 - cy, int(label), int(width)))
    return arms


def _turn(ink, cx, cy, reach):
    arms = [_arms(ink, cx, cy, s, reach) for s in (-1, 1)]
    for side in (0, 1):
        for row, label, width in arms[side]:
            if abs(row) > 2:
                continue
            # A continuous stroke comes back to the same edge at another
            # height. Both heights must have continuation on the opposite side.
            opposite = arms[1 - side]
            continuing = [far for far, _, extent in opposite
                          if abs(far - row) <= 3 and extent >= .32 * reach]
            if not continuing:
                continue
            for other, other_label, _ in arms[side]:
                if other_label != label or not 2.5 <= abs(other - row) <= .45 * reach:
                    continue
                second = []
                for far, far_label, extent in opposite:
                    if abs(far - other) > 3 or extent < max(5, .07 * reach):
                        continue
                    # A short arm can itself turn back in a sinuous contact.
                    # An isolated hatch beside one long arm is weaker evidence.
                    another_turn = any(k == far_label and 2.5 <= abs(h - far) <= .45 * reach
                                       for h, k, _ in opposite)
                    if extent >= .24 * reach or another_turn:
                        second.append(far)
                # The two arms must continue separately and in the same order.
                if any((b - a) * np.sign(other - row) >= 2 for a in continuing for b in second):
                    return {"method": "turn", "turn_side": ("left", "right")[side],
                            "arm_offsets_px": [float(row), float(other)], "turn_width_px": width}
    return None


def _dash_train(samples, reach):
    """Require distinct long strokes and a real paper gap on each side."""
    runs = list(_runs(samples))
    long_runs = [(a, b) for a, b in runs if b - a >= max(5, .10 * reach)]
    if len(long_runs) < 2:
        return False
    gaps = [right[0] - left[1] for left, right in zip(long_runs, long_runs[1:])]
    # Isolated dots in the gaps must not supply most of the apparent support.
    return (any(3 <= g <= .23 * reach for g in gaps) and max(gaps) <= .25 * reach
            and sum(b - a for a, b in long_runs) >= len(samples) * .56)


def _parallel_pattern(band, row, cx, dx, guard, reach):
    """Look for the same ink/paper rhythm on a vertically displaced track.

    Hatch rows can be staggered. Compare both ink and gaps over a sliding
    horizontal phase, ignoring the shaft in both rows and avoiding wraparound.
    """
    distances = np.arange(max(3, round(.06 * reach)), round(.65 * reach) + 1)
    shifted = row + np.r_[-distances, distances][:, None]
    valid = (shifted.min(axis=1) >= 0) & (shifted.max(axis=1) < len(band))
    neighbors = band[shifted[valid], cx + dx].astype(bool)
    target = band[row, cx + dx].astype(bool)
    limit = min(round(reach * .36), len(dx) // 3)
    for phase in range(-limit, limit+1):
        start, stop = max(0, -phase), min(len(dx), len(dx) - phase)
        mask = (abs(dx[start:stop]) > guard) & (abs(dx[start + phase:stop + phase]) > guard)
        a = target[start:stop][mask]
        if a.sum() < .4 * len(a) or (~a).sum() < .12 * len(a):
            continue
        b = neighbors[:, start + phase:stop + phase][:, mask]
        # A continuous line and a blank row must both score poorly.
        ink_match = b[:, a].mean(axis=1)
        gap_match = 1 - b[:, ~a].mean(axis=1)
        if np.any((ink_match >= .80) & (gap_match >= .75)):
            return True
    return False


def _dashed(band, cx, cy, reach):
    # A shallow quadratic permits a gradually changing dip through the shaft.
    dx = np.arange(-reach, reach + 1)
    guard = max(4, round(.09 * reach))
    halves = (dx < -guard, dx > guard)
    slopes = np.linspace(-.5, .5, 41)
    curves = np.linspace(-.09, .09, 7)
    slopes, curves, offsets = np.meshgrid(slopes, curves, (0, -1, 1, -2, 2), indexing='ij')
    track = cy + np.rint(offsets.ravel()[:, None] + slopes.ravel()[:, None] * dx
                         + curves.ravel()[:, None] * dx ** 2 / reach).astype(int)
    samples = band[track, cx + dx]
    left, right = (samples[:, half] for half in halves)
    score = np.minimum(left.mean(axis=1), right.mean(axis=1))
    # Prefer strong, centrally aligned fits. Short rows of hatching can resemble
    # a dashed contact; check for parallel repetitions before accepting a trace.
    for index in np.argsort(-score, kind='stable'):
        if score[index] < .60:
            break
        if not all(_dash_train(part[index], reach) for part in (left, right)):
            continue
        row = track[index]
        if _parallel_pattern(band, row, cx, dx, guard, reach):
            return None
        return {"method": "dashed", "dash_support": float(score[index]),
                "slope": float(slopes.ravel()[index]), "curvature": float(curves.ravel()[index]),
                "dash_offset_px": int(offsets.ravel()[index])}
    return None


def contact_shape(ink, band, cx, cy, reach):
    return _turn(ink, cx, cy, reach) or _dashed(band, cx, cy, reach)
