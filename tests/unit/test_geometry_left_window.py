"""Protect the three spatial requirements of the optional left-edge experiment."""
import cv2 as cv
import numpy as np
import pytest

from geosurf.geometry.prototype_left_window import left_evidence, window_geometry


@pytest.mark.parametrize(("strokes", "expected"), [
    ([(10, 238, 140)], "solid"),                  # May stop at the shaft.
    ([(194, 290, 140)], "none"),                  # No ink outside the left edge.
    ([(10, 194, 140)], "none"),                   # Hits edge, stops before shaft.
    ([(216, 240, 140)], "none"),                  # Isolated mark at the shaft.
    ([(241, 330, 140)], "none"),                  # Only on the other side.
    ([(a, a+11, 140) for a in range(0, 280, 18)], "dashed"),
    ([(a, a+11, y) for a in range(0, 280, 18) for y in (128, 140, 152)], "none"),
])
def test_left_edge_requires_long_approach(strokes, expected):
    image = np.full((500, 400, 3), 255, np.uint8)
    for left, right, y in strokes:
        cv.line(image, (left, y), (right, y), (45, 45, 45), 1, cv.LINE_AA)
    window = window_geometry((240, 20), (240, 480))
    result = left_evidence(image, 240, 140, window)
    assert result["method"] == expected
    for run in result.get("runs", []):
        assert all(window["outside"] <= x <= 240 - window["guard"] for x, _ in run)


def test_missing_outer_strip_is_reported():
    window = window_geometry((12, 20), (12, 480))
    image = np.full((500, 100, 3), 255, np.uint8)
    assert left_evidence(image, 12, 120, window)["method"] == "insufficient_view"
