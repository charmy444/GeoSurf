"""Recover neutral lithology marks from tinted raster fragments."""

import argparse
from pathlib import Path

import cv2 as cv
import numpy as np

def neutral_hatching(image, *, background_size=17, ink_threshold=218):
    """Return grayscale ink after suppressing changes specific to a color channel.

    The closing kernel should exceed typical stroke thickness on the source
    raster. A one-pixel neighborhood of supported ink keeps anti-aliased edges.
    """
    if image.ndim != 3 or image.shape[2] != 3 or not image.size or image.dtype != np.uint8:
        raise ValueError("Ожидается непустое 8-битное BGR-изображение")
    if background_size < 3 or background_size % 2 == 0:
        raise ValueError("Размер окна фона должен быть нечётным и не меньше 3")
    if not 0 < ink_threshold < 255:
        raise ValueError("Порог штриховки должен быть между 0 и 255")

    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (background_size, background_size))
    background = cv.morphologyEx(image, cv.MORPH_CLOSE, kernel)
    difference = cv.subtract(background, image).astype(np.int16)
    common = difference.min(axis=2)
    variation = difference.max(axis=2) - common
    seed = (common - variation > 255 - ink_threshold).astype(np.uint8)
    keep = cv.dilate(seed, np.ones((3, 3), np.uint8))
    return np.where(keep, image.max(axis=2), np.uint8(255))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="PNG исходного разрешения")
    parser.add_argument("output", type=Path, help="Новый PNG со штриховкой")
    parser.add_argument("--background-size", type=int, default=17)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png" or args.output.exists() or args.output.is_symlink():
        parser.error("Укажите новый выходной файл .png")
    image = cv.imread(str(args.input), cv.IMREAD_COLOR)
    if image is None:
        parser.error("Не удалось открыть исходный PNG")
    try:
        cleaned = neutral_hatching(image, background_size=args.background_size)
        ok, png = cv.imencode(".png", cleaned)
        if not ok:
            raise OSError("Не удалось закодировать PNG")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("xb") as target:
            target.write(png.tobytes())
    except (ValueError, OSError, cv.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
