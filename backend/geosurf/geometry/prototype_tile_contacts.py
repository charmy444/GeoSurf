"""Experimental search for contacts hidden by colored ore markings at a well axis."""

import argparse
import json
from pathlib import Path

import cv2 as cv
import numpy as np

from .prototype import labelled_datums
from .prototype_cli import _save_png
from .prototype_report_cache import digest, save_json


def _starts(first, last, size, stride):
    return range(first, max(first + 1, last - (size - stride)), stride)


def tile_rects(profile_rect, size=512, overlap=128):
    """Cover a profile in source coordinates, clipping rectangles at its edges."""
    if not 0 <= overlap < size:
        raise ValueError("Размер квадрата должен быть больше перекрытия")
    x0, y0, x1, y1 = profile_rect
    if x0 >= x1 or y0 >= y1:
        raise ValueError("Пустая область профиля")
    stride = size - overlap
    return [(x, y, min(x + size, x1), min(y + size, y1))
            for y in _starts(y0, y1, size, stride) for x in _starts(x0, x1, size, stride)]


def _segments(image, rect, detector):
    x, y, right, bottom = rect
    patch = image[y:bottom, x:right]
    if min(patch.shape[:2]) < 8:
        return []
    # Relative contrast in all three channels retains grey strokes inside a
    # colored fill. A saturated stroke by itself loses contrast in its hue.
    background = cv.dilate(patch, np.ones((9, 1), np.uint8))
    lightness = 255 - cv.subtract(background, patch).min(axis=2)
    result = detector.detect(lightness)[0]
    if result is None:
        return []
    offset = np.array([x, y, x, y])
    return (result[:, 0] + offset).tolist()


def _project(lines, top, bottom, margin, low, high):
    tx, ty = top
    bx, by = bottom
    tilt = (bx-tx) / (by-ty)
    near = [[], []]
    for rect, (x, y, u, v) in lines:
        if u < x:
            x, y, u, v = u, v, x, y
        width = u-x
        if width < 27:
            continue
        slope = (v-y) / width
        if abs(slope) > .40:
            continue
        center_y = (y + slope*(tx-x-tilt*ty)) / (1-slope*tilt)
        if not low+margin <= center_y <= high-margin:
            continue
        shaft_x = tx + tilt*(center_y-ty)
        # Within the colored strip, the cross-section contact is often absent
        # at the shaft itself. Both line segments must approach that gap.
        if width >= 45 and x < shaft_x-40 and -2 <= shaft_x-u <= 29:
            near[0].append((center_y, slope, width, rect, (x, y, u, v)))
        if u > shaft_x+35 and -2 <= x-shaft_x <= 29:
            near[1].append((center_y, slope, width, rect, (x, y, u, v)))
    return near


def _join(near):
    pairs = []
    for left in near[0]:
        for right in near[1]:
            ly, ls, lw, lr, ll = left
            ry, rs, rw, rr, rl = right
            delta = abs(ly-ry)
            if delta > 3 or abs(ls-rs) > .17:
                continue
            y = (ly+ry)/2
            score = min(lw, 125) + min(rw, 75) - 12*delta - 95*abs(ls-rs)
            pairs.append((y, score, (lr, rr), (ll, rl)))
    result = []
    for y, score, tiles, segments in sorted(pairs, key=lambda pair: -pair[1]):
        if any(abs(y-chosen["y"]) <= 4 for chosen in result):
            continue
        result.append(dict(y=round(y), tiles=sorted(set(tiles)), segments=segments, score=round(score, 1)))
    return result


def detect_tiled_contacts(image, profiles, wells, *, size=512, overlap=128):
    """Suggest supplementary contacts only inside reliably localized ore marks.

    Each candidate preserves the original two opposing line segments and their
    tile rectangles. Matched legacy contacts within four pixels are suppressed.
    """
    detector = cv.createLineSegmentDetector()
    grids = {p["id"]: tile_rects(p["rect"], size, overlap) for p in profiles}
    cache = {}
    datums = {}
    suggestions = []
    for well in wells:
        top, bottom = well["top"], well["bottom"]
        if top[1] >= bottom[1]:
            continue
        key = well["profile_id"]
        known = [p["y"] for p in well["layers"]]
        if well["ore_intervals"] and key not in datums:
            left, upper, right, lower = next(p["rect"] for p in profiles if p["id"] == key)
            axes = [tuple((x-left, y-upper) for x, y in (w["top"], w["bottom"])) for w in wells
                    if w["profile_id"] == key]
            datums[key] = [upper+y for y in labelled_datums(image[upper:lower, left:right], axes)]
        for ore in well["ore_intervals"]:
            low, high = ore["top_y_px"], ore["bottom_y_px"]
            margin = max(8, round((high-low)*.075))
            if high-low <= 2*margin:
                continue
            lines = []
            for rect in grids[key]:
                left, upper, right, lower = rect
                if (right < min(top[0], bottom[0])-12 or left > max(top[0], bottom[0])+12
                        or lower <= low or upper >= high):
                    continue
                if rect not in cache:
                    cache[rect] = _segments(image, rect, detector)
                lines.extend((rect, line) for line in cache[rect])
            candidates = _join(_project(lines, top, bottom, margin, low, high))
            for row in candidates:
                y = row["y"]
                if any(abs(y-horizon) <= 3 for horizon in datums[key]) or any(abs(y-old) <= 4 for old in known):
                    continue
                depth = well["drilled_depth"]
                x = top[0] + (bottom[0]-top[0])*(y-top[1])/(bottom[1]-top[1])
                suggestions.append(dict(**row, x=round(x), well=well["number"], well_top=top,
                                        profile_id=well["profile_id"], depth_m=(
                                            depth*(y-top[1])/(bottom[1]-top[1]) if depth else None)))
                known.append(y)
    return sorted(suggestions, key=lambda row: (row["profile_id"], row["well_top"], row["y"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="PNG исходного разрешения")
    parser.add_argument("baseline", type=Path, help="Исходный результат prototype_report measure")
    parser.add_argument("output", type=Path, help="Новый каталог для JSON и PNG с доказательствами")
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--overlap", type=int, default=128)
    args = parser.parse_args()
    try:
        baseline = json.loads(args.baseline.read_text("utf-8"))
        if baseline.get("status") != "ok" or baseline.get("image_sha256") != digest(args.image):
            raise ValueError("Исходный PNG не совпадает с файлом измерений")
        image = cv.imread(str(args.image), cv.IMREAD_COLOR)
        if image is None:
            raise ValueError("Не удалось открыть PNG")
        contacts = detect_tiled_contacts(image, baseline["profiles"], baseline["wells"],
                                         size=args.size, overlap=args.overlap)
        args.output.mkdir(parents=True, exist_ok=False)
        rects = sorted({rect for c in contacts for rect in c["tiles"]})
        assets = {}
        for i, rect in enumerate(rects, 1):
            x0, y0, x1, y1 = rect
            name = f"tile-{i:02d}.png"
            _save_png(image[y0:y1, x0:x1], args.output / name)
            assets[rect] = name
        for c in contacts:
            c["tiles"] = [dict(rect_px=rect, file=assets[rect]) for rect in c["tiles"]]
        save_json(args.output / "contacts.json", {
            "file": baseline["file"], "image_sha256": baseline["image_sha256"],
            "legend_file": baseline.get("legend_file"), "size": args.size, "overlap": args.overlap,
            "contacts": contacts,
        })
        print(f"Предложено новых контактов: {len(contacts)}")
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
