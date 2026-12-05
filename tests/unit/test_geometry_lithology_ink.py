import sys

import cv2 as cv
import numpy as np
import pytest

from geosurf.geometry import prototype_lithology_ink
from geosurf.geometry.prototype_lithology_ink import neutral_hatching


def test_removes_green_tint_and_contour_with_dark_green_core():
    image = np.full((90, 150, 3), 255, np.uint8)
    image[12:80, 15:135] = (166, 254, 214)
    cv.line(image, (14, 12), (135, 12), (19, 185, 23), 2)
    cv.line(image, (80, 16), (119, 62), (25, 187, 29), 1)
    assert np.all(neutral_hatching(image) == 255)


def test_preserves_achromatic_glyph_and_antialiased_edge_on_a_tint():
    image = np.full((90, 150, 3), (166, 254, 214), np.uint8)
    cv.line(image, (28, 40), (51, 40), (106, 194, 154), 1)
    image[39, 38] = (152, 240, 200)
    image[38, 38] = (152, 240, 200)
    cv.circle(image, (118, 63), 2, (35, 38, 27), -1)
    cleaned = neutral_hatching(image)
    assert np.all(cleaned[40, 28:52] == 194)
    assert cleaned[39, 38] == 240
    assert cleaned[38, 38] == 255
    assert cleaned[63, 118] == 38


def test_preserves_black_patterns_on_plain_white_paper():
    image = np.full((90, 150, 3), 255, np.uint8)
    cv.polylines(image, [np.array([[21, 17], [37, 39], [6, 39]])], True, (28, 28, 28), 1)
    cv.line(image, (53, 12), (93, 26), (120, 120, 120), 1)
    assert np.array_equal(neutral_hatching(image), image[:, :, 0])


def test_rejects_non_raster_input_and_even_background_window():
    with pytest.raises(ValueError):
        neutral_hatching(np.zeros((12, 12), np.uint8))
    with pytest.raises(ValueError):
        neutral_hatching(np.zeros((12, 12, 3), np.uint8), background_size=4)


def test_cli_refuses_to_replace_a_file_created_during_encoding(tmp_path, monkeypatch):
    source, output = tmp_path / "source.png", tmp_path / "result.png"
    cv.imwrite(str(source), np.full((32, 32, 3), 255, np.uint8))
    imencode = cv.imencode

    def concurrent_write(*args):
        output.write_bytes(b"another writer")
        return imencode(*args)

    monkeypatch.setattr(cv, "imencode", concurrent_write)
    monkeypatch.setattr(sys, "argv", ["neutral-hatching", str(source), str(output)])
    with pytest.raises(SystemExit) as failure:
        prototype_lithology_ink.main()
    assert failure.value.code == 2
    assert output.read_bytes() == b"another writer"
