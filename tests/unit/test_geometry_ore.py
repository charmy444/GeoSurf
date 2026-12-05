import cv2
import numpy as np
import pytest

from geosurf.geometry.prototype_ore import detect_ore_intervals


RED = (0, 0, 240)
GREEN = (5, 245, 0)
PINK = (232, 224, 252)
PALE_GREEN = (166, 246, 202)
TOP, BOTTOM = (155, 15), (167, 274)


def _paper():
    image = np.full((300, 360, 3), 255, np.uint8)
    cv2.line(image, TOP, BOTTOM, (55, 55, 55), 1)
    return image


def _x(y):
    return round(TOP[0] + (BOTTOM[0]-TOP[0])*(y-TOP[1])/(BOTTOM[1]-TOP[1]))


def _lens(image, top, base, tint, color, bar):
    left, right = _x(top)-56, _x(top)+65
    mid = (top+base)//2
    pts = np.array([(left,mid),(left+22,top+2),(_x(top),top),(right-17,top+1),
                    (right,mid),(right-23,base-1),(_x(base),base),(left+18,base-1)])
    cv2.fillPoly(image, [pts], tint)
    cv2.polylines(image, [pts], True, color, 1)
    cv2.line(image, (TOP[0],TOP[1]), (BOTTOM[0],BOTTOM[1]), (45,45,45), 1)
    if bar:
        cv2.fillPoly(image,[np.array([(_x(top)+1,top),(_x(top)+6,top),
                                      (_x(base)+6,base),(_x(base)+1,base)])],color)


def test_separate_intersections_and_explicit_grade_lookup():
    image = _paper()
    _lens(image, 44, 71, PINK, RED, True)
    _lens(image, 93, 120, PINK, RED, True)
    _lens(image, 158, 196, PALE_GREEN, GREEN, True)
    grades = {"red":"below_0_01"}  # Intentionally reverse any convention inferred from color.
    result = detect_ore_intervals(image, TOP, BOTTOM, grade_by_color=grades)
    assert [item["grade"] for item in result] == ["below_0_01", "below_0_01", None]
    assert [item["color"] for item in result] == ["red", "red", "green"]
    assert [item["evidence"] for item in result] == ["shaft_bar_and_tint"] * 3
    assert all(item["reported_grade_percent"] is None for item in result)
    assert np.allclose([[r["top_y_px"],r["bottom_y_px"]] for r in result],
                       [[44,71],[93,120],[158,196]],atol=1)
    result = detect_ore_intervals(image,TOP,BOTTOM,grade_by_color={"green":"gte_0_01"})
    assert result[-1]["grade"] == "gte_0_01" and result[0]["grade"] is None


def test_tint_and_colored_contour_can_support_a_black_shaft():
    image = _paper()
    _lens(image, 75, 120, PALE_GREEN, GREEN, False)
    result = detect_ore_intervals(image, TOP, BOTTOM)
    assert len(result) == 1
    assert result[0]["evidence"] == "tint_and_outline"
    assert abs(result[0]["top_y_px"]-75) <= 2 and abs(result[0]["bottom_y_px"]-120) <= 2


def test_rule_out_curves_ticks_scale_boxes_and_a_detached_lens():
    image = _paper()
    cv2.polylines(image,[np.array([(_x(y)+int(5*np.sin(y/3)),y) for y in range(25,190)])],
                  False, RED, 2)
    cv2.rectangle(image, (_x(58)-2,58),(_x(68)+3,68),GREEN,-1)
    cv2.line(image, (10,205),(260,205),RED,1)
    for x in range(12,245,8):
        cv2.line(image,(x,204),(x,209),RED,1)
    cv2.rectangle(image, (TOP[0]+22,215),(TOP[0]+76,234),PINK,-1)
    cv2.rectangle(image, (TOP[0]+22,215),(TOP[0]+76,234),RED,1)
    assert detect_ore_intervals(image, TOP, BOTTOM) == []


def test_unbounded_color_field_and_invalid_legend():
    image = np.full((80,100,3), GREEN, np.uint8)
    assert detect_ore_intervals(image, (50,0),(50,75)) == []
    with pytest.raises(ValueError):
        detect_ore_intervals(image,(50,0),(50,75),grade_by_color={"red":"0.005"})


def test_unfilled_outline_must_extend_beyond_the_bar_on_both_sides():
    image = _paper()
    _lens(image, 83, 115, (255,255,255), RED, True)
    intervals = detect_ore_intervals(image, TOP, BOTTOM)
    assert len(intervals) == 1
    assert intervals[0]["evidence"] == "shaft_bar_and_outline"
    image[:, :TOP[0]] = 255
    assert detect_ore_intervals(image, TOP, BOTTOM) == []
