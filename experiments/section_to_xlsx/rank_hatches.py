"""Rank manually cropped legend swatches by directional texture similarity."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps


def describe(image):
    pixels = np.asarray(ImageOps.grayscale(image), dtype=float)
    ink = np.maximum(np.quantile(pixels, .85) - pixels, 0)
    peak = np.quantile(ink, .99)
    if peak == 0:
        return None
    ink = np.minimum(ink / peak, 1)
    energy = max(1, np.sum(ink**2))
    features = [min(1, 3 * (ink > .33).mean())]
    for offset in (1, 2, 4, 8):
        features.extend([
            np.sum(ink[:, offset:] * ink[:, :-offset]) / energy,
            np.sum(ink[offset:, :] * ink[:-offset, :]) / energy,
        ])
    for offset in (2, 4):
        features.extend([
            np.sum(ink[offset:, offset:] * ink[:-offset, :-offset]) / energy,
            np.sum(ink[offset:, :-offset] * ink[:-offset, offset:]) / energy,
        ])
    return np.array(features)


def describe_at_scales(image):
    descriptors = []
    for scale in (.5, .7, 1, 1.4, 2):
        size = (round(image.width * scale), round(image.height * scale))
        if min(size) <= 8:
            continue
        descriptor = describe(image.resize(size, Image.Resampling.BICUBIC))
        if descriptor is not None:
            descriptors.append(descriptor)
    return descriptors


def rank_hatches(patch, swatches):
    query = describe_at_scales(patch)
    scores = []
    for label, swatch in swatches.items():
        references = describe_at_scales(swatch)
        if query and references:
            distance = min(np.linalg.norm(a - b) for a in query for b in references)
            scores.append({"label": label, "distance": float(distance)})
    return sorted(scores, key=lambda score: score["distance"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch", type=Path)
    parser.add_argument("swatches", type=Path, help="directory with labelled PNG swatches")
    args = parser.parse_args()
    swatches = {}
    for path in sorted(args.swatches.glob("*.png")):
        with Image.open(path) as image:
            swatches[path.stem] = image.convert("L")
    if not swatches:
        parser.error("No PNG legend swatches found")
    with Image.open(args.patch) as patch:
        scores = rank_hatches(patch, swatches)
    print(json.dumps(scores, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
