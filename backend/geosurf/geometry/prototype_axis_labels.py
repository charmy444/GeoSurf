"""Rescue faint shafts using printed headers, marker geometry and line continuity."""

import cv2 as cv
import numpy as np

from .prototype_ocr import _label_lines, _read_number, header_pairs


def _match_marker(gray, bounds, font_height, *, collar):
    """Match a triangle on a shaft at the collar or a transverse bar at the foot."""
    x0, y0, x1, y1 = map(round, bounds)
    x0, y0 = max(0, x0), max(0, y0)
    crop = gray[y0:min(gray.shape[0], y1), x0:min(gray.shape[1], x1)]
    best_score, point = 0, None
    for height in sorted({round(font_height * k) for k in (.85, 1.1, 1.3)}):
        for ratio in ((.36, .41) if collar else (.50, .68, .85)):
            half = max(3, round(ratio * height))
            cx, base = half + 3, height + 3
            template = np.full((base + int(height * .65) + 3, 2 * cx + 1), 255, 'uint8')
            if collar:
                cv.line(template, (cx, 3), (cx - half, base), 0, 1, cv.LINE_AA)
                cv.line(template, (cx, 3), (cx + half, base), 0, 1, cv.LINE_AA)
                cv.line(template, (cx, base), (cx, template.shape[0] - 3), 0, 1, cv.LINE_AA)
            else:
                cv.line(template, (cx, 3), (cx, base), 0, 1, cv.LINE_AA)
            cv.line(template, (cx - half, base), (cx + half, base), 0, 1, cv.LINE_AA)
            if crop.shape[0] < template.shape[0] or crop.shape[1] < template.shape[1]:
                continue
            _, score, _, pos = cv.minMaxLoc(cv.matchTemplate(crop, template, cv.TM_CCOEFF_NORMED))
            if score > best_score:
                best_score, point = score, (x0 + pos[0] + cx, y0 + pos[1] + base)
    return best_score, point


def _find_foot(image, gray, top, font):
    tx, ty = top
    span = 2 * font + .18 * (gray.shape[0] - ty)
    lines = _label_lines(image, (tx - span, ty + 3 * font, tx + span, gray.shape[0]), font * 33)
    best_score, foot = 0, None
    for x, y, label in lines:
        h, w = label.shape
        if not (.65 * font <= h <= 1.5 * font and 1.35 <= w / h <= 6.75
                and abs(x - tx) < (y - ty) * .15 + font):
            continue
        bounds = (x - 1.6 * font, y - 4 * font, x + 1.6 * font, y + .1 * font)
        score, point = _match_marker(gray, bounds, font, collar=False)
        if score < .4:
            continue
        bx, by = point
        ys = np.arange(ty + 2 * font, by - font, 2, dtype=int)
        if not len(ys):
            continue
        xs = np.rint(tx + (bx - tx) * (ys - ty) / (by - ty)).astype(int)
        window = (xs[:, None] + np.arange(-4, 5)).clip(0, gray.shape[1] - 1)
        support = np.mean(gray[ys[:, None], window].min(axis=1) < 210)
        if support < .60 or score * support <= best_score:
            continue
        depth = _read_number(label)
        if depth is not None and float(depth) > 0:
            best_score, foot = score * support, point
    return foot


def complete_axes(image, existing):
    axes = list(existing)
    gray = image.max(axis=2)
    for cx, cy, number, elevation in header_pairs(image):
        font = number.shape[0]
        if any(abs(cx - tx) < font and 0 < ty - cy < 8 * font for (tx, ty), _ in axes):
            continue
        bounds = (cx - 1.35 * font, cy + 1.35 * font, cx + 1.35 * font, cy + 7.5 * font)
        score, top = _match_marker(gray, bounds, font, collar=True)
        if score < .36:
            continue
        well_number = _read_number(number)
        if not well_number or not well_number.isdigit() or _read_number(elevation) is None:
            continue
        foot = _find_foot(image, gray, top, font)
        if foot is not None:
            axes.append((top, foot))
    return sorted(axes)


def find_header_anchors(image):
    """Centers of paired well-label underlines in image coordinates, before OCR."""
    return sorted((int(round(cx)), int(round(cy))) for cx, cy, _, _ in header_pairs(image))
