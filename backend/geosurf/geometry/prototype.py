"""Image-only geometry within an individual cross-section panel, in local (x, y) pixels."""

import cv2
import numpy as np


def _runs(values):
    """Half-open runs of set pixels, including runs touching either edge."""
    changes = np.diff(np.asarray(values, dtype=np.int8), prepend=0, append=0)
    return zip(np.flatnonzero(changes == 1), np.flatnonzero(changes == -1))


def _markers(ink, xs, start, stop, radius):
    """Compact horizontal bars crossing the estimated axis, scored by centering."""
    h, w = ink.shape
    candidates = []
    for y in range(max(0, start), min(h, stop)):
        x = int(xs[y])
        left, right = max(0, x - 3 * radius), min(w, x + 3 * radius + 1)
        if right <= left:
            continue
        for a, b in _runs(ink[y, left:right]):
            a, b = left + a, left + b
            width = b - a
            if not (max(5, radius // 3) <= width <= 3 * radius and a + 1 < x < b - 1):
                continue
            center = (a + b - 1) / 2
            score = width - 2 * abs(center - x)
            candidates.append((score, int(round(center)), y))
    return candidates


def detect_axes(image):
    """Detect near-vertical shafts with a transverse collar and bottom tick."""
    if min(image.shape[:2]) < 8:
        return []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    segments = cv2.createLineSegmentDetector().detect(gray)[0]
    if segments is None:
        return []
    # Long strokes seed an axis. Recover its full extent across small drawing gaps.
    ink = (gray < 155) & (np.ptp(image, axis=2) < 70)
    dark = gray < 105
    radius = max(10, round(h * 0.008))
    tolerance = max(3, round(h * 0.0025))
    ys = np.arange(h)
    axes = []
    for x1, y1, x2, y2 in sorted(segments[:, 0], key=lambda s: -abs(s[3] - s[1])):
        if abs(y2 - y1) < max(22, h * 0.065):
            break
        slope = (x2 - x1) / (y2 - y1)
        if abs(slope) > 0.20:
            continue
        xs = np.rint(x1 + slope * (ys - y1)).astype(int)
        mid_y = round(float((y1 + y2) / 2))
        if min(xs[mid_y], w - 1 - xs[mid_y]) < 3 * radius:
            continue
        if any(top[1] <= mid_y <= bottom[1] and
               abs(_axis_x(top, bottom, mid_y) - xs[mid_y]) <= radius for top, bottom in axes):
            continue
        offsets = np.arange(-tolerance, tolerance + 1)
        supported = ink[ys[:, None], np.clip(xs[:, None] + offsets, 0, w - 1)].any(axis=1)
        gap = max(3, tolerance) | 1
        joined = cv2.morphologyEx(supported.astype('uint8')[:, None], cv2.MORPH_CLOSE,
                                  np.ones((gap, 1), np.uint8))[:, 0]
        for lo, hi in _runs(joined):
            if not (lo <= mid_y < hi and hi - lo > h * 0.12):
                continue
            feet = _markers(dark, xs, hi - radius, hi + tolerance, radius)
            heads = _markers(dark, xs, lo - tolerance, lo + 3 * radius, radius)
            if not feet or not heads:
                continue
            _, bx, by = max(feet)
            _, tx, ty = max(heads)
            # A collar has a triangle directly above the rim; rule out table borders.
            size = max(4, radius // 2)
            above = ink[max(0, ty - 2 * size):max(0, ty - size // 2),
                        max(0, tx - size):min(w, tx + size + 1)]
            if not above.size or above.mean() < 0.07:
                continue
            axes.append(((tx, ty), (bx, by)))
    return sorted(axes)


def _axis_x(top, bottom, y):
    return top[0] + (bottom[0] - top[0]) * (y - top[1]) / (bottom[1] - top[1])


def detect_contacts(image, top, bottom):
    """Trace neutral ridges on both sides of the borehole. Exclude colored logs and water."""
    height = bottom[1] - top[1]
    if height < 12:
        return []
    # Limit work to the adjacent beds. The near-axis curves can obscure one side.
    span = max(22, round(height * 0.095))
    margin = max(5, round(span * 0.55))
    left = max(0, min(top[0], bottom[0]) - span - 2)
    right = min(image.shape[1], max(top[0], bottom[0]) + span + 3)
    y0 = max(0, top[1] - margin)
    roi = image[y0:min(image.shape[0], bottom[1] + margin + 1), left:right]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    # A thin contact is darker than its local background even on a tinted sheet.
    bg = cv2.dilate(gray, np.ones((7, 1), np.uint8))
    ridge = np.minimum(cv2.subtract(bg, gray), 80).astype('float32') / 80
    ridge[np.ptp(roi, axis=2) > 45] = 0
    ridge = cv2.dilate(ridge, np.ones((3, 1), np.uint8))
    y = np.arange(top[1] + 3, bottom[1] - 2)
    x = np.rint(_axis_x(top, bottom, y)).astype(int)
    steps = np.arange(max(3, span // 12), span + 1, 2)
    sides = []
    for sign in (-1, 1):
        dx = sign * steps
        xx = x[:, None] - left + dx
        valid_x = (xx >= 0) & (xx < ridge.shape[1])
        xx = xx.clip(0, ridge.shape[1] - 1)
        best = np.zeros(len(y))
        for slope in np.linspace(-0.55, 0.55, 45):
            yy = y[:, None] - y0 + np.rint(dx * slope).astype(int)
            samples = ridge[yy.clip(0, ridge.shape[0] - 1), xx] * valid_x
            best = np.maximum(best, samples.mean(axis=1))
        sides.append(best)
    weak = np.minimum(*sides)
    strong = np.maximum(*sides)
    score = 0.65 * strong + 0.35 * weak
    # Return one center per supported ridge and keep nearby distinct contacts.
    peaks = []
    for a, b in _runs((score >= 0.60) & (weak >= 0.31)):
        if a == 0 or b == len(y):  # Surface or bottom marker overlaps the search window.
            continue
        best = a + int(np.argmax(score[a:b]))
        plateau = np.flatnonzero(score[a:b] >= score[best] - 0.009)
        center = a + int(round(float(np.mean(plateau))))
        peaks.append((int(x[center]), int(y[center])))
    return peaks


def labelled_datums(image, axes):
    """Recognize a full-profile straight rule with a compact caption above its left end."""
    if len(axes) < 2:
        return []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h = gray.shape[0]
    x_first = min(p[0] for ends in axes for p in ends)
    x_last = max(p[0] for ends in axes for p in ends)
    if x_last - x_first < gray.shape[1] / 8:
        return []
    row_support = (gray[:, x_first:x_last] < 205).mean(axis=1)
    result = []
    for lo, hi in _runs(row_support > 0.94):
        y = lo + int(np.argmax(row_support[lo:hi]))
        if not any(head[1] < y < foot[1] for head, foot in axes):
            continue
        row = (gray[y:y+1] < 205).astype('uint8')
        row = cv2.morphologyEx(row, cv2.MORPH_CLOSE, np.ones((1, 7), np.uint8))
        for start, end in _runs(row[0]):
            if not start < x_first < x_last < end:
                continue
            size = max(10, h // 60)
            caption = gray[max(0, lo-size):lo-1, start:min(x_first, start+4*size)]
            if not caption.size:
                continue
            count, _, stats, _ = cv2.connectedComponentsWithStats((caption < 145).astype('uint8'))
            letters = [box for box in stats[1:count]
                       if size * 0.24 <= box[3] <= size and 2 <= box[2] <= size]
            if len(letters) >= 3 and min(box[0] for box in letters) < size / 2:
                result.append(int(y))
    return result


def detect_profile_axes(image):
    """Find shafts within one profile, including thin axes interrupted by colored logs."""
    from .prototype_axis_labels import complete_axes

    return complete_axes(image, detect_axes(image))
