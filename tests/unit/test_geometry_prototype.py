import cv2
import numpy as np

from geosurf.geometry.prototype import detect_axes, detect_contacts


def test_geometry_on_synthetic_section():
    image = np.full((800, 1200, 3), 255, dtype=np.uint8)
    ink = (24, 24, 24)
    contact = (115, 115, 115)
    water = (175, 95, 10)
    x = 440

    # A horizontal contact, a dipping contact and a separate water level.
    cv2.line(image, (95, 310), (985, 310), contact, 1)
    cv2.line(image, (140, 470), (740, 530), contact, 1)
    cv2.line(image, (95, 205), (985, 205), water, 2)
    cv2.line(image, (95, 140), (985, 140), contact, 1)
    cv2.line(image, (x, 140), (x, 650), ink, 2)
    cv2.line(image, (x - 11, 650), (x + 11, 650), ink, 2)
    cv2.polylines(
        image, [np.array([[x - 8, 140], [x, 120], [x + 8, 140]])], True, ink, 2
    )

    axes = detect_axes(image)
    assert len(axes) == 1
    top, bottom = axes[0]
    np.testing.assert_allclose(top, (x, 140), atol=3)
    np.testing.assert_allclose(bottom, (x, 650), atol=3)
    contacts = detect_contacts(image, top, bottom)
    np.testing.assert_allclose(contacts, [(x, 310), (x, 500)], atol=3)


def test_blank_image_has_no_well_axes():
    image = np.full((400, 640, 3), 255, dtype=np.uint8)
    assert detect_axes(image) == []


def test_labelled_datum_requires_a_caption():
    from geosurf.geometry.prototype import labelled_datums

    image = np.full((800, 1200, 3), 255, dtype=np.uint8)
    axes = [((240, 100), (240, 700)), ((925, 90), (932, 710))]
    for y in [360, 480]:
        cv2.line(image, (95, y), (1040, y), (90, 90, 90))
    cv2.putText(image, "H.1100", (95, 357), cv2.FONT_HERSHEY_SIMPLEX, .43, (0, 0, 0), 1)
    assert labelled_datums(image, axes) == [360]


def test_comparison_uses_each_base_once_and_prefers_lower_total_error():
    from geosurf.geometry.prototype_workbook import match_bases

    assert match_bases([101.0, 100.9, 100.0], [100.85, 100.05], 0.35) == ((1, 0), (2, 1))
    assert match_bases([None, 99.0], [100.0, 98.0], 0.35) == ()
