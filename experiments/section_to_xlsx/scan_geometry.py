"""Scan a raster without an OCR engine or a model and save review evidence."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw

from axis_detection import detect_axes
from geometry import layer_boundary_candidates


def image_digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def scan(image, calibrations):
    axes = detect_axes(image)
    wells = {}
    for number, calibration in calibrations.items():
        wells[number] = {
            "calibration": calibration,
            "boundary_candidates_by_window_px": {
                str(window): [asdict(candidate) for candidate in
                              layer_boundary_candidates(image, window=window, **calibration)]
                for window in (30, 60, 90, 120)
                if calibration["x"] >= window
            },
        }
    return {
        "image_size_px": list(image.size),
        "axis_candidates": [asdict(axis) for axis in axes.candidates],
        "axes_for_review": [asdict(axis) for axis in axes.review],
        "profile_bands": axes.profile_bands,
        "wells_with_manual_calibration": wells,
    }


def save_overlay(image, result, destination):
    preview = image.convert("RGB")
    preview.thumbnail((1600, 1000))
    scale_x = preview.width / image.width
    scale_y = preview.height / image.height
    draw = ImageDraw.Draw(preview)
    for index, axis in enumerate(result["axis_candidates"], 1):
        x1 = round(axis["x_start"] * scale_x)
        y1 = round(axis["y_start"] * scale_y)
        x2 = round(axis["x_end"] * scale_x)
        y2 = round(axis["y_end"] * scale_y)
        draw.line((x1, y1, x2, y2), fill="#a30074", width=2)
        draw.text((x1 + 4, y1), str(index), fill="#a30074", stroke_width=1, stroke_fill="white")
    with destination.open("xb") as file:
        preview.save(file, format="PNG")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="new directory for JSON and overlay")
    parser.add_argument("--calibration", type=Path, help="optional JSON with manually checked anchors")
    args = parser.parse_args()
    calibrations = json.loads(args.calibration.read_text()) if args.calibration else {}
    with Image.open(args.image) as image:
        result = scan(image, calibrations)
        result['source_sha256'] = image_digest(args.image)
        args.output.mkdir(parents=True)
        (args.output / "geometry.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
        save_overlay(image, result, args.output / "axes.png")
    print(f'{len(result["axis_candidates"])} axis candidates: {args.output}')


if __name__ == "__main__":
    main()
