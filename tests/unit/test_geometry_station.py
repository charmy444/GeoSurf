import pytest

from geosurf.geometry.prototype_station import StationCalibration, station_m


def calibration(**overrides):
    anchors = dict(origin_px=[30, 55], axis_end_px=[230, 55],
                   tick_a_px=[400, 180], tick_a_m=10,
                   tick_b_px=[600, 180], tick_b_m=50,
                   ruler_kind="horizontal_distance_m")
    return StationCalibration.from_anchors(**(anchors | overrides))


def test_origin_and_metric_ruler_are_independent():
    axis = calibration()
    assert axis.metres_per_pixel == pytest.approx(.2)
    assert station_m([30, 0], axis) == 0
    assert station_m([140, 400], axis) == pytest.approx(22)
    assert station_m([20, 55], axis) == pytest.approx(-2)
    assert station_m([530, 55], axis) == pytest.approx(100)


def test_axis_sets_direction_even_when_ruler_ticks_are_reversed():
    reversed_ticks = calibration(tick_a_px=[600,180], tick_a_m=50,
                                 tick_b_px=[400,180], tick_b_m=10)
    assert station_m([140,55], reversed_ticks) == pytest.approx(22)
    assert station_m([140,55], calibration(axis_end_px=[20,55])) == pytest.approx(-22)


def test_projection_on_rotated_page_ignores_perpendicular_offset():
    axis = calibration(origin_px=[100, 100], axis_end_px=[180, 160],
                       tick_a_px=[420, 290], tick_b_px=[580, 410])
    assert station_m([180, 160], axis) == pytest.approx(20)
    # The collar has the same along-axis coordinate after a perpendicular shift.
    assert station_m([150, 200], axis) == pytest.approx(20)


@pytest.mark.parametrize("changes", [
    {"origin_px": None}, {"axis_end_px": None}, {"tick_a_px": None},
    {"tick_b_px": None}, {"tick_a_m": None}, {"tick_b_m": None},
    {"ruler_kind": None}, {"ruler_kind": "depth_m"}, {"ruler_kind": "resistivity_ohm_m"},
    {"tick_a_px": [600, 180]}, {"tick_a_m": 50}, {"axis_end_px": [30, 55]},
    {"tick_b_px": [400, 300]}, {"tick_b_m": float("inf")}, {"tick_b_m": True},
    {"origin_px": [float("nan"), 55]}, {"tick_a_px": {"x": 400, "y": 180}},
])
def test_unconfirmed_or_inconsistent_anchors_give_no_station(changes):
    assert calibration(**changes) is None
    assert station_m([140, 55], calibration(**changes)) is None


@pytest.mark.parametrize("point", [None, [], [5], [1, 2, 3], [0, float("nan")]])
def test_invalid_collar_is_not_assigned_zero(point):
    assert station_m(point, calibration()) is None
