"""Signed local station along a straight section with an explicit metric ruler."""

from dataclasses import dataclass
from math import cos, hypot, isfinite, radians
from numbers import Real


Point = tuple[float, float]
_MIN_PARALLEL_COSINE = cos(radians(5))


def _number(value):
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    try:
        value = float(value)
    except OverflowError:
        return None
    return value if isfinite(value) else None


def _point(value):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return None
    x, y = map(_number, value)
    return (x, y) if x is not None and y is not None else None


@dataclass(frozen=True)
class StationCalibration:
    """Prepared origin, positive axis direction and scale in source-image pixels."""

    origin_px: Point
    axis_unit: Point
    metres_per_pixel: float

    @classmethod
    def from_anchors(cls, *, origin_px=None, axis_end_px=None, tick_a_px=None,
                     tick_a_m=None, tick_b_px=None, tick_b_m=None, ruler_kind=None):
        """Validate one straight profile segment and two ticks of a confirmed ruler.

        All points are (x, y) in the same original image, with y increasing down.
        Set ruler_kind to 'horizontal_distance_m' only for a ruler labeled in
        horizontal ground metres. The end of the axis selects positive station.
        The ruler can sit elsewhere on the sheet and its ticks may be reversed.
        The 5° parallelism tolerance accommodates scan skew and tick selection.
        """
        if ruler_kind != "horizontal_distance_m":
            return None
        origin, end = _point(origin_px), _point(axis_end_px)
        first, second = _point(tick_a_px), _point(tick_b_px)
        a, b = _number(tick_a_m), _number(tick_b_m)
        if None in (origin, end, first, second, a, b):
            return None
        dx, dy = end[0] - origin[0], end[1] - origin[1]
        rx, ry = second[0] - first[0], second[1] - first[1]
        axis_length, ruler_length = hypot(dx, dy), hypot(rx, ry)
        if not (0 < axis_length < float("inf") and 0 < ruler_length < float("inf")):
            return None
        axis = dx / axis_length, dy / axis_length
        alignment = axis[0] * (rx / ruler_length) + axis[1] * (ry / ruler_length)
        scale = abs(b - a) / ruler_length
        if abs(alignment) < _MIN_PARALLEL_COSINE or not (scale > 0 and isfinite(scale)):
            return None
        return cls(origin, axis, scale)


def station_m(point_px, calibration: StationCalibration | None) -> float | None:
    """Project a borehole collar onto its own profile axis, relative to its local zero."""
    point = _point(point_px)
    if point is None or calibration is None:
        return None
    dx = point[0] - calibration.origin_px[0]
    dy = point[1] - calibration.origin_px[1]
    along = dx * calibration.axis_unit[0] + dy * calibration.axis_unit[1]
    distance = along * calibration.metres_per_pixel
    return distance if isfinite(distance) else None
