import cv2 as cv
import numpy as np
import pytest

from geosurf.geometry.prototype_tile_contacts import detect_tiled_contacts, tile_rects


def test_overlapping_grid_covers_the_profile_in_source_coordinates():
    bounds = (21, 33, 949, 674)
    boxes = tile_rects(bounds)
    assert boxes[0] == (21, 33, 533, 545)
    assert boxes[1][0] == 405
    coverage = np.zeros((674, 949), np.uint8)
    for x, y, right, bottom in boxes:
        coverage[y:bottom, x:right] += 1
    assert (coverage[33:674, 21:949] > 0).all()
    assert not coverage[:33].any()
    assert (coverage == 4).any()
    with pytest.raises(ValueError):
        tile_rects(bounds, overlap=512)


def _fixture(*, two_sides=True, color=(90, 90, 90), old=()):
    image = np.full((540, 944, 3), 255, np.uint8)
    profiles = [dict(id="P1", rect=(15, 20, 930, 530))]
    well = dict(number="801", profile_id="P1", top=(494, 370), bottom=(496, 520),
                drilled_depth=30, layers=[dict(y=y) for y in old],
                ore_intervals=[dict(top_y_px=406, bottom_y_px=504)])
    cv.rectangle(image, (320, 406), (688, 504), (180, 246, 198), -1)
    cv.line(image, (330, 456), (489, 459), color, 1)
    if two_sides:
        cv.line(image, (512, 460), (651, 463), color, 1)
    cv.rectangle(image, (493, 406), (505, 504), (20, 200, 30), -1)
    return image, profiles, [well]


def test_two_flanks_in_different_tiles_join_at_the_same_well_once():
    result = detect_tiled_contacts(*_fixture())
    assert len(result) == 1
    row = result[0]
    assert row["well"] == "801"
    assert row["x"] == 495
    assert abs(row["y"] - 460) <= 2
    assert row["depth_m"] == pytest.approx((row["y"]-370) * .2)
    assert len(row["tiles"]) == 2


@pytest.mark.parametrize("changes", [dict(two_sides=False), dict(color=(255, 75, 0)), dict(old=(459,))])
def test_one_sided_stroke_saturated_color_and_existing_contact_are_ignored(changes):
    assert detect_tiled_contacts(*_fixture(**changes)) == []


def test_captioned_horizontal_datum_is_filtered_by_the_full_profile():
    image, profiles, wells = _fixture(two_sides=False)
    wells.append(dict(number="802", profile_id="P1", top=(740, 370), bottom=(740, 520),
                      drilled_depth=30, layers=[], ore_intervals=[]))
    cv.line(image, (48, 480), (850, 480), (50, 50, 50), 1)
    cv.putText(image, "1200", (48, 476), cv.FONT_HERSHEY_SIMPLEX, .33, (50, 50, 50), 1)
    assert detect_tiled_contacts(image, profiles, wells) == []
