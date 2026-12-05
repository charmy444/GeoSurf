import cv2 as cv
import numpy as np

from geosurf.geometry.prototype_bilateral import bilateral_evidence


def test_dipping_contact_through_an_obscured_shaft():
    image = np.full((220, 320, 3), 255, np.uint8)
    cv.line(image, (35, 75), (285, 125), (85, 85, 85), 1)
    cv.rectangle(image, (151, 60), (169, 140), (40, 180, 90), -1)
    result = bilateral_evidence(image, 160, 100, 700)
    assert result["decision"] == "keep"
    assert abs(result["left_slope"] - .2) < .05
    assert abs(result["right_slope"] - .2) < .05


def test_one_sided_stroke_and_repeating_hatch_are_not_confirmed():
    image = np.full((220, 320, 3), 255, np.uint8)
    cv.line(image, (50, 100), (160, 100), (85, 85, 85))
    assert bilateral_evidence(image, 160, 100, 700)["decision"] == "review"
    image[:] = 255
    for row in (75, 100, 125):
        for x in range(10, 290, 40):
            cv.line(image, (x, row), (x+12, row), (85, 85, 85))
    assert bilateral_evidence(image, 160, 100, 700)["decision"] == "review"
    assert bilateral_evidence(image, 12, 100, 700)["decision"] == "insufficient_view"
