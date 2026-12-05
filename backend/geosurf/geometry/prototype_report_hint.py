"""Read-only search for an appendix reference matching a manually selected printed phrase."""
import argparse
import hashlib
import json
from pathlib import Path

import cv2 as cv
import numpy as np

from .prototype_ocr import _read_number


def _gray(image):
    return image if image.ndim == 2 else cv.cvtColor(image, cv.COLOR_BGR2GRAY)


def _trim(mask):
    x,y,w,h = cv.boundingRect(mask)
    return mask[y:y+h, x:x+w]


def _signature(mask, width, height):
    resized = cv.resize(mask.astype("float32"), (width, height), interpolation=cv.INTER_AREA)
    signature = cv.GaussianBlur(resized, (3,3), .65)
    return signature / max(1e-8, float(np.linalg.norm(signature)))


def _words(mask, gap):
    ink = np.flatnonzero(mask.any(axis=0))
    if not len(ink):
        return []
    groups = np.split(ink, np.flatnonzero(np.diff(ink)>gap+1)+1)
    return [(int(group[0]), int(group[-1])+1) for group in groups]


def _rect_ok(image, rect):
    l,t,r,b = rect
    return 0 <= l < r <= image.shape[1] and 0 <= t < b <= image.shape[0]


def _reference(image, phrase_rect, number_rect):
    if (not _rect_ok(image, phrase_rect) or not _rect_ok(image, number_rect)
            or number_rect[0] < phrase_rect[2]):
        raise ValueError("Нужны непересекающиеся области фразы и следующего за ней номера.")
    px,py,r,b = phrase_rect
    mask = (_gray(image[py:b,px:r]) < 185).astype("uint8")
    n, labels, stats, _ = cv.connectedComponentsWithStats(mask)
    ink_rect = cv.boundingRect(mask)
    chars = [i for i in range(1,n) if stats[i,3] >= .50*ink_rect[3] and stats[i,4] >= 3]
    if not chars:
        raise ValueError("В выбранной фразе нет букв.")
    first = min(chars,key=lambda i:stats[i,0])
    x,y,w,h,_ = stats[first].tolist()
    glyph = (labels[y:y+h, x:x+w] == first).astype("uint8")
    for gap in (.24,.30,.20,.35):
        words = _words(mask, gap*h)
        if len(words) == 4:
            break
    else:
        raise ValueError("В области образца должны быть четыре слова: Условные обозначения см. прил.")
    shapes = [_trim(mask[:,l:r]) for l,r in words]
    signatures = [_signature(s, round(22*s.shape[1]/s.shape[0]), 22) for s in shapes]
    return dict(anchor=_signature(glyph,35,25), anchor_ratio=w/h, height=h, width=mask.shape[1],
                signatures=signatures, shapes=shapes, phrase_bounds=(px+ink_rect[0],py+ink_rect[1],
                px+ink_rect[0]+ink_rect[2],py+ink_rect[1]+ink_rect[3]), number_rect=number_rect)


def _anchors(page, template, scale_range):
    scale = min(.82, 7000 / max(page.shape))
    preview = cv.resize(page, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
    h0 = template["height"]*scale
    margin = max(4, round(h0*scale_range[1])+3)
    # Keep connected-component labels local even for wide multi-panel scans.
    for start in range(0, len(preview), 700):
        first = max(0, start-margin)
        patch = preview[first:start+700+margin]
        _, labels, stats, _ = cv.connectedComponentsWithStats((patch < 175).astype("uint8"))
        height = stats[:,3].clip(1)
        ratio = stats[:,2]/height
        plausible = ((h0*scale_range[0] <= height) & (height <= h0*scale_range[1])
                     & (.60*template["anchor_ratio"] <= ratio) & (ratio <= 1.45*template["anchor_ratio"])
                     & (stats[:,1]+first >= start) & (stats[:,1]+first < start+700))
        for i in np.flatnonzero(plausible):
            if i == 0:
                continue
            x,y,w,h,_ = stats[i].tolist()
            glyph = (labels[y:y+h,x:x+w] == i).astype("uint8")
            if np.sum(_signature(glyph,35,25)*template["anchor"]) >= .55:
                yield round(x/scale), round((y+first)/scale), h/scale


def _phrase(page, template, x, y, height):
    left, top = max(0, x-round(.12*height)), max(0, round(y-.19*height))
    patch = page[top:round(y+1.4*height),left:round(x+1.24*template["width"]*height/template["height"])]
    mask = (patch < 185).astype("uint8")
    best = None
    for gap in {round(frac*height) for frac in (.18,.23,.29,.35)}:
        words = _words(mask, gap)
        if len(words) < 4:
            continue
        observed = [_trim(mask[:,l:r]) for l,r in words[:4]]
        scores = []
        for glyph, ref, expected in zip(observed, template["shapes"], template["signatures"]):
            relative_ratio = (glyph.shape[1]/glyph.shape[0])/(ref.shape[1]/ref.shape[0])
            if not .78 < relative_ratio < 1.35:
                break
            signature = _signature(glyph,expected.shape[1],expected.shape[0])
            scores.append(float(np.sum(signature*expected)))
        if len(scores) != 4 or min(scores) < .80 or np.mean(scores) < .89:
            continue
        if best and sum(scores) <= sum(best[0]):
            continue
        l,r = words[0][0], words[3][1]
        _, t, _, h = cv.boundingRect(mask[:,l:r])
        best = scores,(left+l,top+t,left+r,top+t+h)
    return best


def _read_integer(page, rect):
    l,t,r,b = rect
    region = page[t:b,l:r]
    mask = (region < 175).astype("uint8")
    x,y,w,h = cv.boundingRect(mask)
    if not h or min(x,y) == 0 or x+w == region.shape[1] or y+h == region.shape[0]:
        return None
    # Fail closed when text, clipped glyphs or decimal punctuation intrudes.
    _, _, stats, _ = cv.connectedComponentsWithStats(mask)
    letters = stats[1:][stats[1:,4] >= max(2,.05*h)]
    if not 1 <= len(letters) <= 3 or not np.all((letters[:,3] >= .65*h) & (letters[:,2] <= 1.25*h)):
        return None
    crop = region[y:y+h,x:x+w]
    readings = {_read_number(crop,grayscale=g) for g in (False,True)} - {None}
    if len(readings) != 1:
        return None
    number = readings.pop()
    if not number.isascii() or not number.isdigit() or len(number) != len(letters) or number.startswith("0"):
        return None
    return int(number), (l+x,t+y,l+x+w,t+y+h)


def find_appendix_hints(reference_image, target_image, phrase_rect, number_rect, *, scale_range=(.5,2.7)):
    """Suggest separately evidenced appendix numbers, never classify or update a file.

    Specify the four-word reference phrase without its number, followed by a
    separate padded window large enough to hold the target's printed number.
    Both rectangles and returned evidence use half-open image coordinates.
    scale_range bounds the ratio of target to reference glyph height.
    """
    if not 0 < scale_range[0] <= scale_range[1]:
        raise ValueError("Нужен положительный диапазон масштабов.")
    template = _reference(reference_image, phrase_rect, number_rect)
    page = _gray(target_image)
    items = {}
    for x,y,height in _anchors(page,template,scale_range):
        match = _phrase(page,template,x,y,height)
        if match is None:
            continue
        scores, box = match
        if box in items:
            continue
        l,t,r,b = box
        sl,st,sr,sb = template["phrase_bounds"]
        kx,ky = (r-l)/(sr-sl), (b-t)/(sb-st)
        nl,nt,nr,nb = number_rect
        search = (round(l+(nl-sl)*kx),round(t+(nt-st)*ky),round(l+(nr-sl)*kx),round(t+(nb-st)*ky))
        if not _rect_ok(page,search):
            continue
        read = _read_integer(page,search)
        if read:
            integer, digit_box = read
            items[box] = dict(suggested_appendix=integer, status="needs_review", phrase_rect=list(box),
                              number_rect=list(digit_box), word_scores=[round(s,3) for s in scores],
                              scale_xy=[round(kx,3),round(ky,3)])
    return sorted(items.values(),key=lambda m:(m["phrase_rect"][1],m["phrase_rect"][0]))


def main():
    parser = argparse.ArgumentParser(description="Предложить ссылки на приложения по выбранному образцу фразы.")
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--reference-sha256", help="Проверить SHA-256 исходного файла до чтения.")
    parser.add_argument("--phrase-rect", type=int, nargs=4, required=True, metavar=("L","T","R","B"))
    parser.add_argument("--number-rect", type=int, nargs=4, required=True, metavar=("L","T","R","B"))
    parser.add_argument("--scale-range", type=float, nargs=2, default=(.5,2.7), metavar=("MIN","MAX"))
    parser.add_argument("pages", type=Path, nargs="+")
    args = parser.parse_args()
    with args.reference.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if args.reference_sha256 and args.reference_sha256.lower() != digest:
        parser.error("SHA-256 файла образца не совпадает.")
    reference = cv.imread(str(args.reference), cv.IMREAD_GRAYSCALE)
    if reference is None:
        parser.error("Не удалось открыть образец.")
    for path in args.pages:
        target = cv.imread(str(path), cv.IMREAD_GRAYSCALE)
        if target is None:
            parser.error(f"Не удалось открыть {path}.")
        hints = find_appendix_hints(reference,target,args.phrase_rect,args.number_rect,scale_range=args.scale_range)
        print(json.dumps(dict(page=str(path), reference_sha256=digest, reference_phrase_rect=args.phrase_rect,
                              reference_number_rect=args.number_rect, hints=hints),ensure_ascii=False))


if __name__ == "__main__":
    main()
