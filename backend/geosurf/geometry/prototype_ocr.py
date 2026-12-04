"""Read numeric well labels near a detected shaft with local Tesseract 5."""

import ctypes as ct
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import cv2 as cv
import numpy as np


def _model_directory():
    local_cache = Path(__file__).resolve().parents[3] / "data" / "tessdata"
    return Path(os.environ.get("TESSDATA_PREFIX", local_cache))


@lru_cache(maxsize=1)
def _library_ocr():
    # Some macOS OpenCV wheels include Tesseract's C API but omit the CLI.
    candidates = sorted((Path(cv.__file__).parent / ".dylibs").glob("libtesseract.*.dylib"))
    model = _model_directory()
    if not candidates or not (model / "eng.traineddata").is_file():
        raise RuntimeError("Установите Tesseract 5 с eng или укажите TESSDATA_PREFIX для библиотеки OpenCV.")
    lib = ct.CDLL(str(candidates[0]))
    ptr, integer, string = ct.c_void_p, ct.c_int, ct.c_char_p
    for name, result, args in (
        ("TessBaseAPICreate", ptr, []),
        ("TessBaseAPIInit3", integer, [ptr, string, string]),
        ("TessBaseAPISetPageSegMode", None, [ptr, integer]),
        ("TessBaseAPISetVariable", integer, [ptr, string, string]),
        ("TessBaseAPISetImage", None, [ptr, ptr, integer, integer, integer, integer]),
        ("TessBaseAPIGetUTF8Text", ptr, [ptr]),
        ("TessDeleteText", None, [ptr]),
        ("TessBaseAPIDelete", None, [ptr]),
    ):
        fn = getattr(lib, name)
        fn.restype = result
        fn.argtypes = args
    return lib, model


def _read_number(crop, *, grayscale=False):
    """Recognize a single digit sequence; reject extra words or punctuation."""
    height, width = crop.shape
    scale = 40 / height
    enlarged = cv.resize(crop, (max(1, round(width * scale)), 40), interpolation=cv.INTER_CUBIC)
    if not grayscale:
        _, enlarged = cv.threshold(enlarged, 0, 255, cv.THRESH_BINARY + cv.THRESH_OTSU)
    page = cv.copyMakeBorder(enlarged, 16, 16, 18, 18, cv.BORDER_CONSTANT, value=255)
    whitelist = "0123456789.,-"
    binary = shutil.which("tesseract")
    if binary:
        command = [binary, "stdin", "stdout", "-l", "eng", "--psm", "7",
                   "-c", f"tessedit_char_whitelist={whitelist}"]
        model = _model_directory()
        if (model / "eng.traineddata").is_file():
            command.extend(["--tessdata-dir", str(model)])
        result = subprocess.run(command, input=cv.imencode(".png", page)[1].tobytes(),
                                capture_output=True, check=True)
        text = result.stdout.decode().strip()
    else:
        lib, model = _library_ocr()
        api = lib.TessBaseAPICreate()
        try:
            if lib.TessBaseAPIInit3(api, os.fsencode(model), b"eng"):
                raise RuntimeError(f"Tesseract не загрузил eng из {model}")
            lib.TessBaseAPISetPageSegMode(api, 7)
            lib.TessBaseAPISetVariable(api, b"tessedit_char_whitelist", whitelist.encode())
            lib.TessBaseAPISetImage(api, page.ctypes.data, page.shape[1], page.shape[0], 1, page.strides[0])
            data = lib.TessBaseAPIGetUTF8Text(api)
            if not data:
                return None
            try:
                text = ct.string_at(data).decode().strip()
            finally:
                lib.TessDeleteText(data)
        finally:
            lib.TessBaseAPIDelete(api)
    return text.replace(",", ".") if re.fullmatch(r"-?\d+(?:[.,]\d+)?", text) else None


def _label_lines(image, rect, shaft_height, *, blue=False):
    """Find aligned digit-sized components; retain punctuation inside each line."""
    h, w = image.shape[:2]
    x0, y0, x1, y1 = [round(v) for v in rect]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x0 >= x1 or y0 >= y1:
        return []
    patch = image[y0:y1, x0:x1]
    if blue:
        b, g, r = (plane.astype(np.int16) for plane in cv.split(patch))
        ink = np.where(b >= g - 42, b - r, 0)
        gray = (255 - np.clip(ink * 2, 0, 255)).astype("uint8")
    else:
        gray = patch.max(axis=2)
        gray[np.ptp(patch, axis=2) > 40] = 255
    _, _, stats, _ = cv.connectedComponentsWithStats((gray < 175).astype("uint8"), connectivity=8)
    components = stats[1:].tolist()
    groups = []
    for x, y, width, height, area in sorted(components, key=lambda box: box[1]):
        if not (max(5, shaft_height * .009) <= height <= shaft_height * .06
                and .12 * height <= width <= (2.5 if blue else 1.25) * height and area >= height):
            continue
        mid = y + height / 2
        group = next((g for g in groups if abs(mid - g[0]) < height * .35), None)
        if group is None:
            group = [mid, []]
            groups.append(group)
        group[1].append((x, y, width, height))
    lines = []
    for _, chars in groups:
        runs = []
        for box in sorted(chars):
            if runs:
                previous_x, _, previous_width, _ = runs[-1][-1]
                gap = box[0] - (previous_x + previous_width)
            if not runs or gap > box[3] * 1.25:
                runs.append([])
            runs[-1].append(box)
        for run in runs:
            if len(run) < 2:
                continue
            left = min(x for x, y, w, h in run)
            top = min(y for x, y, w, h in run)
            right = max(x + w for x, y, w, h in run)
            bottom = max(y + h for x, y, w, h in run)
            # A leading minus is shorter than a digit, hence outside the digit group.
            glyph_height = bottom - top
            sign_left = [x for x, y, w, h, area in components
                         if 0 <= left - (x + w) < .35 * glyph_height
                         and .2 * glyph_height <= w <= .8 * glyph_height
                         and h <= .25 * glyph_height
                         and abs(y + h / 2 - (top + bottom) / 2) <= .15 * glyph_height]
            left = min([left, *sign_left])
            center_x = x0 + (left + right) / 2
            center_y = y0 + (top + bottom) / 2
            lines.append((center_x, center_y, gray[top:bottom, left:right]))
    return lines


def _isolated_row(gray, x, y, width, rule_height, *, above):
    """Split at the underline even when antialiasing joins it to a short digit."""
    left, right = max(0, round(x - .43 * width)), round(x + 1.43 * width)
    start, stop = ((max(0, round(y - .8 * width)), y) if above
                   else (y + rule_height, round(y + rule_height + .9 * width)))
    patch = gray[start:stop, left:right]
    if not patch.size:
        return None
    mask = patch < 164
    active = mask.sum(axis=1) >= max(2, width * .06)
    ends = np.flatnonzero(np.diff(active.astype(int), prepend=0, append=0)).reshape(-1, 2)
    for lo, hi in ends:
        if not .16 * width <= hi - lo <= .6 * width:
            continue
        band = mask[lo:hi]
        cols = np.flatnonzero(band.any(axis=0))
        first, last = cols[0], cols[-1] + 1
        groups = 1 + np.count_nonzero(np.diff(cols) > 1)
        if groups < 2 or abs(left + (first + last) / 2 - (x + width / 2)) > .2 * width:
            continue
        distance = y - (start + hi) if above else lo
        min_width, max_width, max_gap = (.48, 1.12, .16) if above else (.58, 1.8, .29)
        if distance <= max_gap * width and min_width * width <= last - first <= max_width * width:
            return patch[lo:hi, first:last]
    return None


def header_pairs(image):
    """Yield an underline center and the aligned number/elevation images around it."""
    if image.shape[0] < 5 or image.shape[1] < 10:
        return
    gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
    min_width = max(9, max(gray.shape) // 280) | 1
    rules = cv.morphologyEx((gray < 220).astype("uint8"), cv.MORPH_OPEN,
                            np.ones((1, min_width), "uint8"))
    _, _, stats, _ = cv.connectedComponentsWithStats(rules)
    for x, y, width, height, area in stats[1:].tolist():
        if not (8 < width < min(500, image.shape[1] / 3) and width > 6 * height
                and height <= max(3, width / 10) and area > .48 * width * height):
            continue
        cx, cy = x + width / 2, y + height / 2
        upper = _isolated_row(gray, x, y, width, height, above=True)
        lower = _isolated_row(gray, x, y, width, height, above=False)
        if upper is not None and lower is not None and .75 <= upper.shape[0] / lower.shape[0] <= 1.45:
            yield cx, cy, upper, lower
            continue
        lines = _label_lines(image, (cx - .95 * width, cy - .8 * width,
                                     cx + .95 * width, cy + .9 * width), width * 13)
        number = elevation = None
        for line_x, line_y, glyphs in lines:
            if abs(line_x - cx) >= .20 * width:
                continue
            h, w = glyphs.shape
            if .4 * width < w < 1.4 * width and 0 < cy - (line_y + h / 2) < .20 * width:
                number = glyphs
            if .5 * width < w < 1.8 * width and 0 < line_y - h / 2 - cy < .35 * width:
                elevation = glyphs
        if number is not None and elevation is not None:
            yield cx, cy, number, elevation


def read_labels(image, top, bottom):
    """Return well number and metric labels. Missing/unreadable values stay None."""
    x, y = top
    xb, yb = bottom
    height = yb - y
    if height <= 0:
        raise ValueError("Забой должен находиться ниже устья")
    # Measure lettering independently of shaft length: a shallow well may have
    # the same label size as a deep well on the same drawing.
    half = max(round(.17 * height), 90)
    left, start = max(0, x - half), max(0, y - max(round(.24 * height), 150))
    header_window = image[start:y, left:min(image.shape[1], x + half + 1)]
    pairs = [(abs(left + cx - x), upper, lower)
             for cx, cy, upper, lower in header_pairs(header_window)
             if abs(left + cx - x) <= upper.shape[0]
             and 0 < y - (start + cy) < 8 * upper.shape[0]]
    if pairs:
        _, upper, lower = min(pairs, key=lambda pair: pair[0])
        number, collar = _read_number(upper), _read_number(lower)
        font = max(upper.shape[0], lower.shape[0])
    else:
        heads = _label_lines(image, (x - half, start, x + half, y), height)
        heads = sorted((line for line in heads if abs(line[0] - x) < .045 * height),
                       key=lambda line: -line[1])
        collar = _read_number(heads[0][2]) if heads else None
        if len(heads) == 1 and collar and collar.isdigit():
            collar = None
        number = _read_number(heads[1][2]) if len(heads) >= 2 else None
        font = heads[0][2].shape[0] if heads else max(5, round(.025 * height))
    label_scale = max(height, 30 * font)
    footer = _label_lines(image, (xb - half, yb + 1, xb + half, yb + max(height * .09, 4 * font)),
                          label_scale)
    footer = sorted((line for line in footer if abs(line[0] - xb) < max(.075 * height, 1.5 * font)),
                    key=lambda line: (line[0] - xb) ** 2 + (line[1] - yb) ** 2)
    depth = _read_number(footer[0][2]) if footer else None
    # A shallow water level's label may sit just above the collar. The arrow
    # and label can be on either side of the shaft depending on the sheet.
    water = _label_lines(image, (x - max(half, 7 * font), y - 2 * font,
                                 x + max(half, 7 * font), yb), label_scale, blue=True)
    water.sort(key=lambda line: line[1])
    water_depth = None
    for _, _, glyphs in water:
        # Keep low-contrast cyan decimal points visible, especially on colored beds.
        for grayscale in (True, False):
            observed = _read_number(glyphs, grayscale=grayscale)
            if observed and float(observed) >= 0 and (depth is None or float(observed) <= float(depth)):
                water_depth = observed
                break
        if water_depth is not None:
            break
    return {
        "number": number if number and number.isdigit() else None,
        "collar_elevation": float(collar) if collar else None,
        "drilled_depth": float(depth) if depth and float(depth) > 0 else None,
        "water_depth": float(water_depth) if water_depth else None,
    }
