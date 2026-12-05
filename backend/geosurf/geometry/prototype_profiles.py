"""Find nonoverlapping cross-section panels in original sheet coordinates."""

import cv2
import numpy as np

from .prototype import _runs, detect_axes
from .prototype_ocr import header_pairs
from .prototype_titles import title_rects


def _preview(image):
    height, width = image.shape[:2]
    scale = min(1.0, 1800 / max(height, width))
    small = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                       interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), scale


def _page_frames(gray, scale, width, height):
    """Recognize separate framed sheets pasted onto a canvas, before splitting their contents."""
    contours, _ = cv2.findContours((gray < 180).astype("uint8"), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rects = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w * h < gray.size * .05 or cv2.contourArea(c) < w * h * .90:
            continue
        if len(cv2.approxPolyDP(c, .012 * cv2.arcLength(c, True), True)) != 4:
            continue
        rects.append((max(0, int(x / scale)), max(0, int(y / scale)),
                      min(width, round((x + w) / scale)), min(height, round((y + h) / scale))))
    if len(rects) > 1 and sum((r-l)*(b-t) for l,t,r,b in rects) > width * height * .60:
        return sorted(rects, key=lambda r: (r[1], r[0]))
    return [(0, 0, width, height)]


def _whitespace(signal, start, stop, minimum, noise, *, last=False, detail=None):
    """Find a continuous gutter between two occupied regions."""
    start = max(0, int(np.ceil(start)))
    stop = min(len(signal), int(np.floor(stop)))
    if start >= stop:
        return None
    gaps = [(start+a, start+b) for a, b in _runs(signal[start:stop] <= noise) if b-a >= minimum]
    if not gaps:
        return None
    left, right = gaps[-1] if last else max(gaps, key=lambda gap: gap[1]-gap[0])
    if detail is not None:
        # Stay inside the confirmed gutter, but keep labels extending into it at other depths.
        refined = _whitespace(detail, left, right, minimum, noise)
        if refined is not None:
            return refined
    return (left + right) // 2


def _panels_by_whitespace(page, anchors):
    h, w = page.shape[:2]
    if len(anchors) < 2:
        return [(0, 0, w, h)]
    gray, scale = _preview(page)
    ink = gray < 240
    height, width = gray.shape
    headers = sorted(((x*scale, y*scale) for x,y,_ in anchors), key=lambda p:p[1])
    font = max(2, float(np.median([size for _,_,size in anchors])) * scale)
    # Ignore the left/right frame strokes when looking for a horizontal gutter.
    margin = max(1, min(width//5, round(width*.023)))
    density = ink[:, margin:width-margin].sum(axis=1)
    bands = []
    band_top = 0
    current = [headers[0]]
    for x, y in headers[1:]:
        prev_y = current[-1][1]
        cut = None
        if y - prev_y > 8 * font:
            window = (prev_y + 4*font, y - 5*font, 2*font)
            # A thin shaft can be the only ink in many consecutive rows. Prefer a
            # genuinely clear band below it and the plan strip before tolerating scan noise.
            cut = _whitespace(density, *window, 0, last=True)
            if cut is None:
                cut = _whitespace(density, *window, max(2, width*.006))
        if cut is not None:
            bands.append((band_top, cut, current))
            band_top, current = cut, []
        current.append((x, y))
    bands.append((band_top, height, current))

    rects = []
    for upper, lower, group in bands:
        # Measure a gutter through the upper beds: plan lines and the stamp can
        # cross empty space elsewhere on the page and are not separate profiles.
        first_y = max(upper, int(min(y for _,y in group) + 2*font))
        last_y = min(lower, max(first_y + 1, round(max(y for _,y in group) + 13*font)))
        signal = ink[first_y:last_y].sum(axis=0)
        detail_end = max(last_y, round(upper + .75 * (lower - upper)))
        detail = ink[upper:detail_end].sum(axis=0)
        cuts = [0]
        xs = sorted(x for x,_ in group)
        for left, right in zip(xs, xs[1:]):
            cut = _whitespace(signal, left+2*font, right-2*font, 2*font, 0, detail=detail)
            if cut is not None:
                cuts.append(cut)
        cuts.append(width)
        for x0,x1 in zip(cuts,cuts[1:]):
            rects.append((round(x0/scale), round(upper/scale), w if x1==width else round(x1/scale),
                          h if lower==height else round(lower/scale)))
    return rects


def _panels_by_title(image, anchors):
    """Split a shared region only when each heading identifies a distinct drawing."""
    titles = title_rects(image)
    if len(titles) < 2 or len(titles) > len(anchors):
        return []
    gray, scale = _preview(image)
    height, width = gray.shape
    titles = [tuple(round(v * scale) for v in rect) for rect in titles]
    collars = [(round(x * scale), round(y * scale)) for x, y in anchors]
    font = max(2, round(np.median([b - t for _, t, _, b in titles])))
    ink = (gray < 242).astype("uint8")
    # Join neighbouring strokes in a drawing, keeping nearby drawings independent.
    kernel = max(3, round(.7 * font) | 1)
    joined = cv2.dilate(ink, np.ones((kernel, kernel), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(joined)
    bodies = [(x, y, x + w, y + h) for x, y, w, h, _ in stats[1:].tolist()
              if w >= 5 * font and h >= 4 * font and (w < width or h < height)
              and any(x <= cx < x + w and y - 5 * font <= cy < y + h for cx, cy in collars)]
    crops = []
    for left, top, right, bottom in titles:
        center = (left + right) / 2
        nearby = [body for body in bodies if body[0] <= center < body[2]
                  and top - 3 * font <= body[1] <= bottom + 10 * font]
        if len(nearby) != 1:
            return []
        l, t, r, b = nearby[0]
        crops.append((min(left, l), min(top, t), max(right, r), b))

    # A paired label from a stamp can resemble a collar. An unassigned label
    # with a vertical stroke below it may be an untitled section: keep the old layout.
    for x, y in collars:
        if any(l <= x < r and t <= y < b for l, t, r, b in crops):
            continue
        half_width = font // 2
        strip = ink[y + font:y + 12 * font, max(0, x - half_width):x + half_width + 1]
        if any(stop - start >= 3 * font for start, stop in _runs(strip.any(axis=1))):
            return []
    padded = []
    for index, (l, t, r, b) in enumerate(crops):
        left, top, right = max(0, l - font), max(0, t - 3 * font), min(width, r + font)
        for other_left, other_top, other_right, other_bottom in crops[:index] + crops[index + 1:]:
            if other_right <= l:
                left = max(left, (other_right + l) // 2)
            elif r <= other_left:
                right = min(right, (r + other_left) // 2)
            elif other_bottom <= t:
                top = max(top, other_bottom)
            elif other_top < b:
                return []
        padded.append((left, top, right, b))
    # A sheet frame below the plan would otherwise extend a crop to the page edge.
    bottom_border = np.flatnonzero(ink[-font:].mean(axis=1) > .8)
    page_end = height - font + int(bottom_border[0]) if bottom_border.size else height
    panels = []
    for l, t, r, b in padded:
        limit = min((top for left, top, right, _ in padded if top >= b and left < r and l < right),
                    default=max(b, page_end))
        # Include the horizontal plan and its labels below the section when present.
        end = b
        for start, stop in _runs(ink[b:limit, l:r].any(axis=1)):
            if b + start - end > 5 * font:
                break
            end = b + stop
        lower = min(limit, end + font)
        panels.append((max(0, round(l / scale)), max(0, round(t / scale)),
                       min(image.shape[1], round(r / scale)), min(image.shape[0], round(lower / scale))))
    return panels


def _panels_on_page(page):
    anchors = [(x, y, digits.shape[0]) for x, y, digits, _ in header_pairs(page)]
    if not anchors:
        anchors = [(x, y, max(5, (by - y) / 35)) for (x, y), (_, by) in detect_axes(page)]
    rects = []
    for rect in _panels_by_whitespace(page, anchors):
        x, y, r, b = rect
        local = [(cx - x, cy - y) for cx, cy, _ in anchors if x <= cx < r and y <= cy < b]
        split = _panels_by_title(page[y:b, x:r], local) if len(local) >= 2 else []
        if split:
            rects.extend((x + l, y + t, x + right, y + bottom) for l, t, right, bottom in split)
        else:
            rects.append(rect)
    return rects


def detect_profile_rects(image):
    gray, scale = _preview(image)
    h, w = image.shape[:2]
    rects = []
    for x, y, x1, y1 in _page_frames(gray, scale, w, h):
        for l, t, r, b in _panels_on_page(image[y:y1, x:x1]):
            rects.append((x+l, y+t, x+r, y+b))
    return rects


def hinted_regions(shape, hints):
    """Validate manual rectangles in input pixels, retaining the operator's ordering and labels."""
    h, w = shape[:2]
    regions = []
    if not isinstance(hints, list) or not hints:
        raise ValueError("Ожидается непустой список областей с rect_px")
    for hint in hints:
        box = hint.get("rect_px") if isinstance(hint, dict) else None
        if not isinstance(box, dict) or any(type(box.get(k)) is not int for k in ("x", "y", "width", "height")):
            raise ValueError("rect_px требует целых x, y, width и height")
        x, y = box["x"], box["y"]
        r, b = x + box["width"], y + box["height"]
        if not (0 <= x < r <= w and 0 <= y < b <= h):
            raise ValueError("Прямоугольник выходит за границы изображения или пуст")
        if any(x < right and r > left and y < bottom and b > top for (left, top, right, bottom), _ in regions):
            raise ValueError("Области профилей пересекаются")
        name = hint.get("name")
        if name is not None and not isinstance(name, str):
            raise ValueError("Имя области должно быть строкой")
        regions.append(((x, y, r, b), name))
    return regions
