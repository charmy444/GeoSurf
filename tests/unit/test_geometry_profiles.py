import cv2
import numpy as np
import pytest

from geosurf.geometry.prototype_cli import extract_sheet
from geosurf.geometry.prototype_profiles import detect_profile_rects, hinted_regions


def _draw_panel(image, left, top, right, centers):
    for level in (85, 125, 165):
        cv2.line(image, (left, top+level), (right, top+level), (110,)*3, 1)
    for x in centers:
        for value, baseline in (("4817", 32), ("198.25", 57)):
            width = cv2.getTextSize(value, cv2.FONT_HERSHEY_SIMPLEX, .65, 1)[0][0]
            cv2.putText(image, value, (x-width//2, top+baseline), cv2.FONT_HERSHEY_SIMPLEX, .65,
                        (20,)*3, 1, cv2.LINE_AA)
            if baseline == 32:
                cv2.line(image, (x-width//2, top+36), (x+width//2, top+36), (30,)*3)
        cv2.line(image, (x, top+85), (x, top+220), (55,)*3)


def test_one_frame_with_two_rows_and_disconnected_lower_fragment():
    image = np.full((800, 1200, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (4, 4), (1195, 795), (0,)*3, 2)
    _draw_panel(image, 40, 35, 1150, (110, 1080))
    _draw_panel(image, 40, 420, 400, (220,))
    _draw_panel(image, 550, 419, 1150, (600, 1010))
    cv2.line(image, (449, 635), (1100, 635), (60,)*3)  # Datum extends left of the right panel
    cv2.line(image, (100, 310), (1120, 310), (80,)*3)  # Plan line under upper section
    cv2.rectangle(image, (860, 710), (1195, 795), (0,)*3, 2)  # Sheet stamp
    top, left, right = detect_profile_rects(image)
    assert 310 < top[3] < 420
    assert 400 < left[2] == right[0] < 449
    assert top == (0, 0, 1200, left[1])
    assert left[1] == right[1] and right[2:] == (1200, 800)


def test_manual_panels_keep_original_coordinates_and_independent_depths(monkeypatch):
    from geosurf.geometry import prototype_cli, prototype_ocr

    image = np.full((300, 240, 3), 255, dtype=np.uint8)
    monkeypatch.setattr(prototype_cli, "detect_profile_axes", lambda crop: [((20, 15), (20, 85))])
    monkeypatch.setattr(prototype_ocr, "read_labels", lambda crop, *_: dict(
        number="12", collar_elevation=140, drilled_depth=crop.shape[0], water_depth=None))
    monkeypatch.setattr(prototype_cli, "_layer_points", lambda *_: [(20, 50, "contact")])
    hints = [dict(name="Юг", rect_px=dict(x=20, y=10, width=80, height=100)),
             dict(name="Север", rect_px=dict(x=120, y=110, width=120, height=180))]
    wells, profiles = extract_sheet(image, profile_hints=hints)
    assert [(p["name"], p["method"]) for p in profiles] == [("Юг", "manual"), ("Север", "manual")]
    assert [(w["profile_id"], w["number"], w["top"], w["bottom"]) for w in wells] == [
        ("P1", "12", (40, 25), (40, 95)), ("P2", "12", (140, 125), (140, 195))]
    assert [(w["layers"][0]["y"], w["layers"][0]["depth"]) for w in wells] == [(60, 50), (160, 90)]


@pytest.mark.parametrize("bounds", [
    [(0, 0, 55, 80), (54, 40, 6, 40)], [(0, 0, 81, 80)], [(2, 2, 0, 2)], [(True, 1, 5, 5)],
])
def test_invalid_manual_rectangles(bounds):
    hints = [dict(rect_px=dict(zip(("x", "y", "width", "height"), rect))) for rect in bounds]
    with pytest.raises(ValueError):
        hinted_regions((80, 80, 3), hints)
