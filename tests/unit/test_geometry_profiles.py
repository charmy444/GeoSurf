from pathlib import Path

import cv2
import numpy as np
import pytest

from geosurf.geometry.prototype_cli import extract_sheet
from geosurf.geometry.prototype_profiles import _panels_by_title, detect_profile_rects, hinted_regions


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


def _staggered_drawings():
    image = np.full((980, 1520, 3), 255, dtype=np.uint8)
    title = cv2.imread(str(Path(__file__).parents[1] / "fixtures/geometry-line-heading.png"))
    panels = [(30, 20, 600, 540, (100, 520)), (710, 32, 1470, 278, (790, 1310)),
              (850, 330, 1430, 731, (930, 1350)), (40, 588, 690, 935, (130, 580))]
    for left, y, right, bottom, centers in panels:
        tx = (right + left - title.shape[1]) // 2
        image[y:y+title.shape[0], tx:tx+title.shape[1]] = title
        _draw_panel(image, left, y+28, right, centers)
        for x in range(left, right, 16):
            cv2.line(image, (x, y+113), (x, bottom), (150,)*3)
        cv2.line(image, (left, bottom), (right, bottom), (100,)*3)
    # The gap in the first drawing is crossed by a single continuous datum.
    cv2.rectangle(image, (205, 132), (345, 528), (255,)*3, -1)
    cv2.line(image, (30, 200), (600, 200), (90,)*3)
    return image, panels


def test_staggered_drawings_with_repeated_line_title_and_an_internal_gap():
    image, panels = _staggered_drawings()
    result = detect_profile_rects(image)
    assert len(result) == len(panels)
    for (l, t, r, b), (left, y, right, bottom, _) in zip(result, panels):
        assert l <= left < right < r and t <= y + 3 < bottom < b
    for i, (l, t, r, b) in enumerate(result):
        assert all(r <= ol or ore <= l or b <= ot or ob <= t for ol, ot, ore, ob in result[i+1:])


def test_unassigned_header_only_vetoes_split_when_a_shaft_is_visible():
    image, panels = _staggered_drawings()
    anchors = [(x, y+64) for _, y, _, _, centers in panels for x in centers]
    # Copy an underlined label below the right-hand plan as a stamp lookalike.
    image[800:865, 1210:1290] = image[48:113, 60:140]
    anchors.append((1250, 836))
    assert len(_panels_by_title(image, anchors)) == 4
    cv2.line(image, (1250, 877), (1250, 970), (80,)*3)
    assert _panels_by_title(image, anchors) == []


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
