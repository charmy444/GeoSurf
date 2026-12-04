import cv2
import numpy as np
import pytest

from geosurf.geometry import prototype_axis_labels, prototype_ocr
from geosurf.geometry.prototype import detect_profile_axes
from geosurf.geometry.prototype_axis_labels import find_header_anchors


def _text(image, value, center, baseline, color):
    font = cv2.FONT_HERSHEY_SIMPLEX
    width = cv2.getTextSize(value, font, .65, 1)[0][0]
    cv2.putText(image, value, (center - width // 2, baseline), font, .65, color, 1, cv2.LINE_AA)
    return width


@pytest.fixture
def faint_profile():
    image = np.full((450, 680, 3), 255, 'uint8')
    for x in (166, 491):
        width = _text(image, '8247', x, 48, (30,) * 3)
        cv2.line(image, (x - width // 2, 52), (x + width // 2, 52), (50,) * 3, 1)
        _text(image, '1070.20', x, 73, (30,) * 3)
        triangle = np.array([[x - 6, 121], [x, 104], [x + 6, 121]])
        cv2.polylines(image, [triangle], True, (70,) * 3, 1, cv2.LINE_AA)
        cv2.line(image, (x - 10, 302), (x + 10, 302), (85,) * 3, 1)
        _text(image, '42.5', x, 332, (30,) * 3)
    # The second set of printed labels and markers has no connecting shaft.
    cv2.line(image, (166, 121), (166, 302), (163,) * 3, 1)
    _text(image, '7.5', 124, 170, (245, 210, 35))
    return image


@pytest.mark.parametrize('scale', [1., .5])
def test_header_locations_survive_resampling(faint_profile, scale):
    scan = cv2.resize(faint_profile, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    expected = np.array([(166, 52), (491, 52)]) * scale
    np.testing.assert_allclose(find_header_anchors(scan), expected, atol=1)


def test_faint_shaft_requires_continuity_between_markers(faint_profile, monkeypatch):
    # Isolate geometry from the optional OCR engine and its external language files.
    monkeypatch.setattr(prototype_axis_labels, '_read_number', lambda glyphs: '42')
    axes = detect_profile_axes(faint_profile)
    np.testing.assert_allclose(axes, [[(166, 121), (166, 302)]], atol=2)


def test_shallow_well_reads_left_water_label_and_leaves_blank_unmarked(faint_profile, monkeypatch):
    def read_number(glyphs, *, grayscale=False):
        return '7.5' if grayscale else '42'
    monkeypatch.setattr(prototype_ocr, '_read_number', read_number)
    well = ((166, 121), (166, 302))
    assert prototype_ocr.read_labels(faint_profile, *well)['water_depth'] == 7.5
    faint_profile[140:178, 80:150] = 255
    assert prototype_ocr.read_labels(faint_profile, *well)['water_depth'] is None
