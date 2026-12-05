"""Read the repeated well ID and its five-field ore inscription near a well foot."""
from decimal import Decimal
import re

import cv2
import numpy as np

from .prototype_ocr import _label_lines, _read_number


def _separate(line):
    """Split only at four printed mid-height dashes; preserve decimal punctuation."""
    h, w = line.shape
    _, _, stats, _ = cv2.connectedComponentsWithStats((line < 170).astype("uint8"))
    dashes = sorted((x, x+bw) for x, y, bw, bh, _ in stats[1:].tolist()
                    if .19*h <= bw <= 1.15*h and bw >= 1.8*bh and .28*h <= y+bh/2 <= .75*h)
    if len(dashes) != 4:
        return None
    parts = [line[:, left:right] for left,right in
             zip([0]+[r for _,r in dashes], [l for l,_ in dashes]+[w])]
    if any(part.shape[1] < .24*h for part in parts):
        return None
    return parts


def _visible_number(crop, *, individual_digits=False):
    """Two OCR renderings cannot override the observed digit and decimal counts."""
    recognitions = {_read_number(crop, grayscale=gray) for gray in (False, True)} - {None}
    h = crop.shape[0]
    _, _, stats, _ = cv2.connectedComponentsWithStats((crop < 170).astype("uint8"))
    digits = sorted((x,y,w,bh) for x,y,w,bh,area in stats[1:].tolist()
                    if bh >= .60*h and w >= .09*h and area >= .55*h)
    if individual_digits and len(recognitions) == 2:
        # The known well number is not used to break a tie. Read a disputed
        # digit as an isolated glyph, e.g. a slash-top 7 mistaken for 1 in a run.
        a, b = sorted(recognitions)
        if a.isdigit() and b.isdigit() and len(a) == len(b) == len(digits):
            different = [i for i in range(len(a)) if a[i] != b[i]]
            if len(different) == 1:
                i = different[0]
                x,y,w,bh = digits[i]
                single = crop[y:y+bh, x:x+w]
                votes = {_read_number(single, grayscale=g) for g in (False,True)} - {None}
                if len(votes) == 1:
                    recognitions = {r for r in recognitions if r[i] in votes}
    if len(recognitions) != 1:
        return None
    text = recognitions.pop()
    if not re.fullmatch(r"\d+(?:\.\d+)?", text):
        return None
    points = [(x,y) for x,y,w,bh,area in stats[1:].tolist()
              if y >= .54*h and bh < .40*h and w <= .42*h and area >= 1]
    if len(digits) != sum(char.isdigit() for char in text) or len(points) != text.count("."):
        return None
    # Guard against reading the correct number of digits with the decimal
    # shifted to a different position. Leading zeros are part of the inscription.
    if points and sum(x < points[0][0] for x, *_ in digits) != text.index("."):
        return None
    return text


def _rect(cx, cy, crop):
    h,w = crop.shape
    return (round(cx-w/2), round(cy-h/2), round(cx+w/2), round(cy+h/2))


def _readings(lines, number, xfoot, shaft):
    # Work from the distinctive long five-field row first. This avoids
    # running OCR on footer depths, plotting symbols, and plan-view well IDs.
    for cx, cy, crop in lines:
        h, w = crop.shape
        if not (8*h <= w <= 40*h and abs(cx-xfoot) <= max(.32*shaft, 5*h)):
            continue
        chunks = _separate(crop)
        if chunks is None:
            continue
        headers = [(hx,hy,head) for hx,hy,head in lines
                   if .50*h <= cy-hy <= 3.2*h and abs(cx-hx) <= 1.25*h
                   and .65*h <= head.shape[0] <= 1.6*h
                   and .30*len(number)*head.shape[0] <= head.shape[1] <= len(number)*head.shape[0]]
        if len(headers) != 1:
            continue
        hx, hy, head = headers[0]
        if _visible_number(head, individual_digits=True) != number:
            continue
        fields = [_visible_number(part) for part in chunks]
        if None in fields:
            continue
        top, bottom, thickness, grade, product = map(Decimal, fields)
        # Compare as printed, including the independent rounding of all three
        # fields. A discrepancy remains an observation for the caller to review.
        tolerance = sum(Decimal(1).scaleb(v.as_tuple().exponent) for v in (top, bottom, thickness))/2
        head_rect = _rect(hx, hy, head)
        row_rect = _rect(cx, cy, crop)
        rect = (min(head_rect[0], row_rect[0]), head_rect[1],
                max(head_rect[2], row_rect[2]), row_rect[3])
        yield dict(top_depth_m=float(top), bottom_depth_m=float(bottom), thickness_m=float(thickness),
                   grade_percent=float(grade), product=float(product), rect=rect,
                   raw_text=f"{number}\n{'-'.join(fields)}",
                   thickness_consistent=abs(bottom-top-thickness) <= tolerance)


def read_ore_labels(image, profile_rect, well):
    """Return paired ID + inscription observations, independent of ore geometry.

    image is the BGR sheet. profile_rect=(left,top,right,bottom), well['top'] and
    well['bottom'] all use sheet coordinates. Each output rect is half-open.
    raw_text preserves the recognized digits/trailing zeroes, normalizing decimal
    separators to periods and separators between fields to hyphens.
    """
    number = str(well.get("number") or "")
    if not number.isascii() or not number.isdigit():
        return []
    xfoot, yfoot = well["bottom"]
    shaft = yfoot - well["top"][1]
    x0, y0, x1, y1 = map(int, profile_rect)
    if shaft <= 0 or not (x0 <= xfoot < x1 and y0 <= yfoot < y1):
        return []
    half = max(48, .70*shaft, .085*(x1-x0))
    rect = (max(x0, xfoot-half), max(y0, yfoot-.06*shaft), min(x1, xfoot+half+1),
            min(y1, yfoot+max(1.05*shaft, .16*(y1-y0))))
    # Two local estimates accommodate a shallow well with normal-size labels
    # and a deep, tightly lettered section, without re-running OCR on duplicates.
    scales = {max(100, shaft), max(100, round((x1-x0)*.115))}
    unique = {}
    for scale in sorted(scales):
        for cx,cy,crop in _label_lines(image, rect, scale):
            unique[_rect(cx,cy,crop)] = (cx,cy,crop)
    return sorted(_readings(list(unique.values()), number, xfoot, shaft), key=lambda r:r["rect"][1])
