"""Offline left-edge experiment on the existing raster-only base candidates."""
import argparse
import json
from pathlib import Path

import cv2 as cv
import numpy as np

from .prototype import _runs
from .prototype_cli import extract_sheet
from .prototype_contact_shapes import _dash_train, _parallel_pattern
from .prototype_lithology_ink import neutral_hatching
from .prototype_report_cache import digest


def window_geometry(top, bottom):
    height = bottom[1] - top[1]
    if height <= 0:
        raise ValueError("Устье должно находиться выше забоя")
    half = max(24, round(.10 * height))
    left = min(top[0], bottom[0]) - half
    return dict(left=left, right=max(top[0], bottom[0]) + half,
                outside=left - max(10, round(.035 * height)),
                guard=max(3, round(.005 * height)))


def edge_masks(image):
    """Canny locates stroke edges; their neutral dark cores supply the trace."""
    neutral = neutral_hatching(image)
    contrast = 255 - cv.convertScaleAbs(255 - neutral, alpha=2)
    edges = cv.Canny(cv.GaussianBlur(contrast, (3, 3), 0), 50, 150)
    near_edge = cv.dilate(edges, np.ones((5, 5), np.uint8))
    _, cores = cv.threshold(neutral, 229, 255, cv.THRESH_BINARY_INV)
    return edges, cv.bitwise_and(cores, near_edge)


def left_evidence(image, x, y, window):
    """Test support outside the window, across its left edge and up to the shaft.

    All coordinates, including the returned runs, refer to the supplied profile.
    A small guard excludes the shaft stroke. No pixel beyond the axis is used.
    """
    outer, edge, guard = (window[k] for k in ("outside", "left", "guard"))
    end = x - guard
    reach = x - outer
    if not outer < edge < end:
        raise ValueError("Левая граница окна должна лежать между внешней полосой и стволом")
    # Leave vertical room for the curve search and displaced hatch rows.
    rise = round(1.65 * reach) + 10
    height, width = image.shape[:2]
    if outer < 0 or x >= width or not 0 <= y < height:
        return {"method": "insufficient_view"}
    top, bottom = max(0, y - rise), min(height, y + rise + 1)
    # Pad the outer end of the Canny input; trimming the right end at the guard
    # keeps the shaft and logging curves out of both preprocessing and scoring.
    start = max(0, outer - 10)
    _, ink = edge_masks(image[top:bottom, start:end+1])
    ink = ink[:, outer-start:].copy()
    contours, _ = cv.findContours(ink, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    retained = np.zeros_like(ink)
    for contour in contours:
        if cv.boundingRect(contour)[2] >= 4:
            cv.drawContours(retained, [contour], -1, 255, cv.FILLED)
    band = cv.dilate(ink & retained, np.ones((3, 1), np.uint8)) > 0
    dx = np.arange(-reach, -guard + 1)
    cols = np.arange(len(dx))
    slope, bend, offset = np.meshgrid(np.linspace(-.70, .70, 57),
                                      np.linspace(-.15, .15, 7), (0, -1, 1), indexing="ij")
    rows = (y-top + np.rint(offset.ravel()[:, None] + slope.ravel()[:, None] * dx
                            + bend.ravel()[:, None] * dx**2 / reach).astype(int))
    valid = (rows.min(axis=1) >= 0) & (rows.max(axis=1) < len(band))
    rows = rows[valid]
    if not len(rows):
        return {"method": "insufficient_view"}
    hits = band[rows, cols]
    border = edge - outer
    mid = (border + len(cols)) // 2
    coverage = np.column_stack([hits[:, s].mean(axis=1) for s in
                                (slice(None, border), slice(border, mid), slice(mid, None))])
    weakest = coverage.min(axis=1)
    quality = weakest + hits.mean(axis=1) * .25
    # Equal coverage prefers a track anchored on the candidate and a mild bend.
    quality -= .003 * abs(offset.ravel()[valid]) + .002 * abs(bend.ravel()[valid])
    ranking = np.argsort(-quality, kind="stable")

    def evidence(i, method):
        # Record visible stretches only; the illustrative overlay preserves gaps.
        points = np.column_stack((outer + cols, top + rows[i]))
        return dict(method=method, runs=[points[a:b].tolist() for a, b in _runs(hits[i])],
                    coverage=coverage[i].tolist())

    for i in ranking[weakest[ranking] >= .86]:
        gaps = [b-a for a, b in _runs(~hits[i])]
        if max(gaps, default=0) <= 2 and hits[i, -2:].any():
            return evidence(i, "solid")

    for i in ranking[weakest[ranking] >= .38]:
        row, hit = rows[i], hits[i]
        # Check that aligned marks end near the axis and flank the window edge.
        max_gap = max(4, round(.13 * reach))
        if not (hit[-max_gap:].any() and hit[max(0, border-max_gap):border].any()
                and hit[border:border+max_gap].any() and _dash_train(hit, reach)):
            continue
        if _parallel_pattern(band, row, reach, dx, guard=guard, reach=reach):
            continue
        return evidence(i, "dashed")
    return {"method": "none"}


def measure(image):
    wells, profiles = extract_sheet(image, include_local_marks=True)
    by_id = {p["id"]: p["rect"] for p in profiles}
    for well in wells:
        l, t, r, b = by_id[well["profile_id"]]
        window = window_geometry(well["top"], well["bottom"])
        local_window = {k: v if k == "guard" else v-l for k, v in window.items()}
        well["window"] = window
        for order, layer in enumerate(well["layers"], 1):
            evidence = left_evidence(image[t:b, l:r], layer["x"]-l, layer["y"]-t, local_window)
            for run in evidence.get("runs", []):
                for point in run:
                    point[0] += l
                    point[1] += t
            layer.update(order=order, **evidence)
    return dict(shape=list(image.shape), profiles=profiles, wells=wells)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path, help="Новый JSON с координатами и видимыми участками линий")
    args = parser.parse_args()
    image = cv.imread(str(args.image))
    if image is None:
        parser.error("Не удалось прочитать изображение")
    result = measure(image)
    result["sha256"] = digest(args.image)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False)


if __name__ == "__main__":
    main()
