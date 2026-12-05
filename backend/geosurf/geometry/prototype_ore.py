"""Measure red and green ore symbols where a known bore intersects a section.

Coordinates are local to the supplied BGR image, with y increasing downwards.
A color is a geometric observation. Its grade requires an explicit legend.
"""

from collections.abc import Mapping

import cv2
import numpy as np

from .prototype import _axis_x, _runs


_GRADES = {"below_0_01", "gte_0_01"}


def _scan_masks(image, top, bottom):
    """Sample horizontal scanlines perpendicular to the local vertical image direction."""
    h, w = image.shape[:2]
    first = max(0, int(np.ceil(top[1])))
    last = min(h - 1, int(np.floor(bottom[1])))
    if last - first < 3:
        return None
    ys = np.arange(first, last + 1)
    xs = np.rint(_axis_x(top, bottom, ys)).astype(int)
    reach = int(np.clip(round((bottom[1] - top[1]) * .075), 14, 70))
    offsets = np.arange(-3 * reach, 3 * reach + 1)
    columns = xs[:, None] + offsets
    valid = (columns >= 0) & (columns < w)
    pixels = image[ys[:, None], np.clip(columns, 0, w - 1)].astype(np.int16)
    return ys, offsets, pixels, valid, reach


def _color_masks(pixels, valid, channel):
    dominant = pixels[:, :, channel]
    competitors = [i for i in range(3) if i != channel]
    excess = dominant - np.maximum(pixels[:, :, competitors[0]], pixels[:, :, competitors[1]])
    strong = valid & (dominant >= 95) & (excess >= 64)
    tint = valid & (dominant >= 130) & (excess >= 8)
    return strong, tint


def _bar_runs(strong, offsets, reach):
    center = len(offsets) // 2
    # The scanner outlines the colored bar in black and often puts the bar just
    # to one side of the shaft. Its inner edge must still touch that shaft.
    tolerance = max(2, round(reach * .12))
    smooth = cv2.morphologyEx(strong.astype("uint8"), cv2.MORPH_OPEN,
                              np.ones((2, 2), "uint8"), anchor=(0, 0))
    left_edges = np.zeros(len(strong), int)
    right_edges = np.zeros(len(strong), int)
    for i, row in enumerate(smooth[:, center-reach:center+reach+1]):
        runs = [(a-reach, b-reach) for a, b in _runs(row)]
        touching = [(a, b) for a, b in runs if a <= tolerance and b > -tolerance
                    and 2 <= b-a < reach and a > -reach and b <= reach]
        if touching:
            left_edges[i], right_edges[i] = max(touching, key=lambda pair: pair[1]-pair[0])
    active = (right_edges > left_edges).astype("uint8")[:, None]
    closed = cv2.morphologyEx(active, cv2.MORPH_CLOSE, np.ones((3, 1), "uint8"))[:, 0]
    for lo, hi in _runs(closed):
        good = right_edges[lo:hi] > left_edges[lo:hi]
        if np.count_nonzero(good) < 3 or np.mean(good) < .70:
            continue
        a = left_edges[lo:hi][good]
        b = right_edges[lo:hi][good]
        bar_width = np.median(b-a)
        if hi-lo < max(3, .24*bar_width) or np.median(np.abs((a+b)-np.median(a+b))) > bar_width:
            continue
        # The opening is biased one pixel towards the upper-left. Re-sample
        # the unmodified bar interior to read the actual top/bottom raster rows.
        core_left = center + int(np.ceil(np.median(a) + .28*bar_width))
        core_right = max(core_left+1, center + int(np.ceil(np.median(b) - .22*bar_width)))
        visible = strong[:, core_left:core_right].mean(axis=1) >= .64
        candidates = [(l, r) for l, r in _runs(visible) if r > lo and l < hi]
        if not candidates:
            continue
        # Preserve internal one-pixel print defects, but exclude isolated color
        # elsewhere in the column beyond this continuous on-axis bar.
        end_slack = max(2, round(.45*bar_width))
        start = max(lo-end_slack, min(l for l, _ in candidates))
        stop = min(hi+end_slack, max(r for _, r in candidates))
        yield int(start), int(stop), float(bar_width)


def _flank(tint, strong, offsets, lo, hi, width):
    """Require a laterally extensive fill or two colored boundaries outside the bar."""
    inner = max(5, int(np.ceil(1.40*width)))
    outer = min(int(offsets[-1]), inner + max(9, round(width*2.7)))
    flanks = [(offsets >= inner) & (offsets <= outer),
              (offsets <= -inner) & (offsets >= -outer)]
    if not all(mask.any() for mask in flanks):
        return None
    fill = [float(tint[lo:hi, mask].mean()) for mask in flanks]
    if min(fill) >= .16 and max(fill) >= .46:
        return "shaft_bar_and_tint"
    # An unfilled lens has only an outline. Inspect each flank independently
    # so a jagged log confined to one side cannot supply the evidence. One
    # horizontal scale stroke cannot serve as both boundaries.
    pad = max(1, min(round(width*.65), (hi-lo-1)//3))
    if hi-lo < 2*pad+2:
        return None
    for y in (lo, hi-1):
        window = strong[max(0, y-pad):min(len(strong), y+pad+1)]
        if min(window[:, side].any(axis=0).mean() for side in flanks) < .60:
            return None
    return "shaft_bar_and_outline"


def _filled_intersections(strong, tint, offsets, reach):
    """A filled, outlined lens can be cut by a black shaft which hides its color."""
    inside = max(3, round(reach*.23))
    outer = max(inside + 5, round(reach*.70))
    left = (offsets >= -outer) & (offsets <= -inside)
    right = (offsets >= inside) & (offsets <= outer)
    fractions = np.minimum(tint[:,left].mean(axis=1), tint[:,right].mean(axis=1))
    core = (fractions >= .58).astype("uint8")[:,None]
    smooth = cv2.morphologyEx(core, cv2.MORPH_CLOSE, np.ones((3,1), "uint8"))[:,0]
    for lo, hi in _runs(smooth):
        if hi-lo < 4 or lo == 0 or hi == len(strong):
            continue
        pad = max(1, min(round(outer*.35), (hi-lo-1)//3))
        # Verify the two separate colored boundaries right beside the shaft.
        # A tinted background block or a nearby nonintersecting lens is insufficient.
        colored_borders = []
        for y in (lo, hi-1):
            win = strong[max(0, y-pad):min(len(strong), y+pad+1)]
            colored_borders.append(min(win[:,m].any(axis=0).mean() for m in (left,right)))
        if min(colored_borders) >= .55:
            yield int(lo), int(hi), "tint_and_outline"


def detect_ore_intervals(image_bgr, top, bottom, *, grade_by_color: Mapping | None = None):
    """Return vertical intersections as red/green pixel observations, ordered by depth.

    top and bottom are shaft (x,y) coordinates in the same frame as the BGR array.
    Both reported ordinates are inclusive pixel centers. grade_by_color may map
    either color to below_0_01 or gte_0_01. An omitted color keeps grade=None.
    An empty list means no supported intersection was detected on this raster.
    """
    grades = {} if grade_by_color is None else grade_by_color
    if any(k not in {"red", "green"} or v not in _GRADES for k, v in grades.items()):
        raise ValueError("grade_by_color accepts red/green and below_0_01/gte_0_01")
    if image_bgr.ndim != 3 or image_bgr.shape[2] != 3 or not image_bgr.size or bottom[1] <= top[1]:
        return []
    part = _scan_masks(image_bgr, top, bottom)
    if part is None:
        return []
    ys, offsets, pixels, valid, reach = part
    result = []
    for color, channel in (("red", 2), ("green", 1)):
        strong, tint = _color_masks(pixels, valid, channel)
        selected = []
        for lo, hi, width in _bar_runs(strong, offsets, reach):
            evidence = _flank(tint, strong, offsets, lo, hi, width)
            if evidence:
                if selected and lo < selected[-1][1]:
                    prev_lo, prev_hi, prev_evidence = selected.pop()
                    selected.append((prev_lo, max(prev_hi, hi), prev_evidence))
                else:
                    selected.append((lo, hi, evidence))
        for lo, hi, evidence in _filled_intersections(strong, tint, offsets, reach):
            if not any(start < hi and lo < stop for start, stop, _ in selected):
                selected.append((lo, hi, evidence))
        for lo, hi, evidence in selected:
            result.append({"color":color, "grade":grades.get(color), "top_y_px":int(ys[lo]),
                           "bottom_y_px":int(ys[hi-1]), "evidence":evidence,
                           "reported_grade_percent":None})
    return sorted(result, key=lambda item:(item["top_y_px"], item["bottom_y_px"], item["color"]))
