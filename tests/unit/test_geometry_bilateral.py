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


def test_two_crossings_of_one_turn_can_be_kept_separately():
    image = np.full((220, 320, 3), 255, np.uint8)
    for y in (93, 107):
        cv.line(image, (44, y), (160, y), (82, 82, 82))
    cv.ellipse(image, (160, 100), (25, 7), 0, -90, 90, (82, 82, 82), 1)
    for y in (93, 107):
        assert bilateral_evidence(image, 160, y, 700)["method"] == "turn"
    assert bilateral_evidence(image, 160, 100, 700)["decision"] == "review"
    image[:, :150] = 255
    assert bilateral_evidence(image, 160, 93, 700)["decision"] == "review"


def test_dashes_must_form_an_isolated_contact_to_rescue_it():
    image = np.full((220, 320, 3), 255, np.uint8)
    for row in (100, 118):
        for x in range(10, 310, 25):
            cv.line(image, (x, row), (x + 15, row), (75, 75, 75))
        result = bilateral_evidence(image, 160, 100, 700)
        if row == 100:
            assert result["method"] == "dashed"
        else:
            assert result["decision"] == "review"


def test_staggered_hatch_rows_do_not_supply_a_dashed_contact():
    image = np.full((330, 410, 3), 255, np.uint8)
    for row in range(-2, 3):
        y = 154 + 24 * row
        for x in range(3 + 11 * (row % 2), 405, 23):
            cv.line(image, (x, y), (x + 14, y), (85, 85, 85))
    assert bilateral_evidence(image, 196, 154, 700)["decision"] == "review"


def test_a_single_short_hatch_beside_one_long_arm_cannot_confirm_a_turn():
    image = np.full((220, 320, 3), 255, np.uint8)
    cv.line(image, (44, 93), (160, 93), (82, 82, 82))
    cv.line(image, (147, 107), (160, 107), (82, 82, 82))
    cv.ellipse(image, (160, 100), (25, 7), 0, -90, 90, (82, 82, 82), 1)
    assert bilateral_evidence(image, 160, 93, 700)["decision"] == "review"
