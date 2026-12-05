"""Recognize printed «Поисковая линия N» above the collars in an individual panel."""

import cv2 as cv
import numpy as np

from .prototype_ocr import _read_number


def _text_runs(gray):
    mask = (gray < 176).astype("uint8")
    _, labels, stats, _ = cv.connectedComponentsWithStats(mask, connectivity=8)
    # Connect nearby characters along their baseline. Titles in another column
    # or the corner orientation labels may share the same height on the page.
    active = []
    for label in sorted(range(1, len(stats)), key=lambda i: stats[i, 0]):
        x, y, w, h, area = (int(v) for v in stats[label])
        if h < 6 or not (1 <= w <= 2 * h and area >= h):
            continue
        box = (x, y, w, h, label)
        keep = []
        best = None
        best_error = float("inf")
        for run in active:
            px, py, pw, ph, _ = run[-1]
            gap = x - px - pw
            if gap > ph:
                if len(run) >= 15:
                    yield labels, run
                continue
            keep.append(run)
            error = abs((y + h) - (py + ph))
            shorter, taller = min(h, ph), max(h, ph)
            if (gap >= -0.22 * shorter and taller < 1.7 * shorter
                    and error <= max(2, 0.18 * shorter) and error < best_error):
                best, best_error = run, error
        active = keep
        if best is None:
            active.append([box])
        else:
            best.append(box)
    for run in active:
        if len(run) >= 15:
            yield labels, run


def _title_prefix(labels, boxes):
    """Match the two-word glyph pattern; no Cyrillic OCR pack or sheet template needed."""
    if len(boxes) > 20:
        return False
    h = float(np.median([b[3] for b in boxes[1:14]]))
    gaps = [b[0] - a[0] - a[2] for a, b in zip(boxes, boxes[1:])]
    # Spaces after the nine letters of Поисковая and the five letters of линия.
    word_gap = min(gaps[8], gaps[13])
    other_gaps = [v for i, v in enumerate(gaps) if i not in (8, 13)]
    if word_gap < max(2, 0.17 * h, np.median(other_gaps) + 0.12 * h) or max(other_gaps) > word_gap:
        return False

    masks = []
    for x, y, w, height, index in boxes[:14]:
        glyph = (labels[y:y+height, x:x+w] == index).astype("uint8")
        masks.append(cv.resize(glyph, (24, 28), interpolation=cv.INTER_NEAREST))

    def similar(i, j):
        a, b = masks[i], masks[j]
        return 2 * int((a & b).sum()) / int(a.sum() + b.sum())

    # The spellings share о at 1/5, и at 2/10/12, я at 8/13 (zero-based).
    if min(similar(i, j) for i, j in ((1, 5), (2, 10), (2, 12), (8, 13))) < 0.75:
        return False
    if max(similar(i, j) for i, j in ((1, 4), (3, 8), (2, 6))) > 0.80:
        return False
    # о has a closed bowl; с does not. This rejects many unrelated word pairs.
    def holes(glyph):
        _, hierarchy = cv.findContours(glyph, cv.RETR_CCOMP, cv.CHAIN_APPROX_SIMPLE)
        return int((hierarchy[0, :, 3] >= 0).sum()) if hierarchy is not None else 0
    return holes(masks[1]) >= 1 and holes(masks[3]) == 0


def _title_runs(gray):
    for labels, boxes in _text_runs(gray):
        if _title_prefix(labels, boxes):
            yield boxes


def title_rects(image):
    """Locate individual printed headings, retaining repeated line numbers by position."""
    h, w = image.shape[:2]
    scale = min(1.3, 3200 / max(w, h))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    resized = cv.resize(image, size, interpolation=cv.INTER_AREA if scale < 1 else cv.INTER_CUBIC)
    rects = []
    for boxes in _title_runs(resized.max(axis=2)):
        rect = (boxes[0][0], min(b[1] for b in boxes), boxes[-1][0] + boxes[-1][2],
                max(b[1] + b[3] for b in boxes))
        rects.append(tuple(round(v / scale) for v in rect))
    return sorted(rects, key=lambda rect: (rect[1], rect[0]))


def read_line_title(image, axes):
    """Return a literal heading, or None when absent or ambiguous in this panel."""
    if not axes:
        return None
    top = min(a[0][1] for a in axes)
    if top < 8:
        return None
    gray = image[:top].max(axis=2)
    headings = set()
    for boxes in _title_runs(gray):
        digits = boxes[14:]
        x = min(b[0] for b in digits)
        y = min(b[1] for b in digits)
        right = max(b[0] + b[2] for b in digits)
        bottom = max(b[1] + b[3] for b in digits)
        number = _read_number(gray[y:bottom, x:right])
        if number and number.isdigit() and len(number) == len(digits):
            headings.add(f"Поисковая линия {number}")
    return next(iter(headings)) if len(headings) == 1 else None
