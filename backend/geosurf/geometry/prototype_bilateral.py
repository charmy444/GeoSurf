"""Offline diagnostic for the continuation of an existing contact across a shaft."""

import cv2 as cv
import numpy as np

from .prototype_lithology_ink import neutral_hatching
from .prototype_contact_shapes import contact_shape


def bilateral_evidence(image, x, y, shaft_height):
    """Measure neutral line support in two consecutive windows on each side.

    The input is an individual profile in native resolution. Slopes on both
    sides of the straight-line test share a crossing and may differ by up to
    0.15. If it fails, look for a returning stroke or a dashed contact. The
    support field always describes the straight-line test; method identifies
    the evidence used for acceptance. Incomplete views are reported separately.
    """
    reach = max(24, round(shaft_height * .11))
    inner = max(4, round(shaft_height * .015))
    rise = int(np.ceil(.65 * reach))
    # Leave room for the local background filter and raster tolerance.
    pad = 10
    h, w = image.shape[:2]
    if x-reach < 0 or x+reach >= w or y-rise-2 < 0 or y+rise+2 >= h:
        return {"decision": "insufficient_view"}
    left = max(0, x-reach-pad)
    top = max(0, y-rise-pad)
    crop = image[top:y+rise+pad+1, left:x+reach+pad+1]
    ink = (neutral_hatching(crop) < 225).astype(np.uint8)
    band = cv.dilate(ink, np.ones((3, 1), np.uint8))
    distance = np.arange(inner, reach+1)
    slopes = np.linspace(-.65, .65, 53)
    compatible = np.abs(slopes[:, None] - slopes[None, :]) <= .15 + 1e-10
    best = None
    for offset in (0, -1, 1):
        sides = []
        for side in (-1, 1):
            dx = side * distance
            ys = y-top+offset+np.rint(slopes[:, None]*dx).astype(int)
            samples = band[ys, x-left+dx]
            near, far = np.array_split(samples, 2, axis=1)
            sides.append(np.column_stack((near.mean(axis=1), far.mean(axis=1))))
        lhs, rhs = sides
        scores = np.minimum(lhs.min(axis=1)[:, None], rhs.min(axis=1)[None, :])
        scores[~compatible] = -1
        # Among equally supported traces prefer the largest total ink support.
        score = scores.max()
        totals = lhs.sum(axis=1)[:, None] + rhs.sum(axis=1)[None, :]
        i, j = np.unravel_index(np.argmax(np.where(scores == score, totals, -1)), scores.shape)
        quality = (score, totals[i, j])
        if best is None or quality > best[0]:
            best = (quality, offset, i, j, lhs[i], rhs[j])
    (score, _), offset, i, j, left_support, right_support = best
    result = {
        "decision": "keep" if score >= .70 else "review",
        "support": float(score),
        "left_near_far": left_support.tolist(),
        "right_near_far": right_support.tolist(),
        "offset_px": offset,
        "left_slope": float(slopes[i]),
        "right_slope": float(slopes[j]),
        "inner_px": inner,
        "outer_px": reach,
    }
    if result["decision"] == "keep":
        result["method"] = "straight"
    else:
        shape = contact_shape(ink, band, x-left, y-top, reach)
        if shape is not None:
            result.update(decision="keep", **shape)
    return result
