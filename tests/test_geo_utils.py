import math
from types import SimpleNamespace

import pytest

from errors import ApiError
from services import geo_service


def test_identical_coordinates_return_zero():
    assert geo_service.haversine(28.6139, 77.2090, 28.6139, 77.2090) == 0.0


def test_known_coordinate_pair_matches_expected_distance():
    distance = geo_service.haversine(0.0, 0.0, 0.0, 0.001)
    assert abs(distance - 111.3195) <= 0.5


def test_radius_boundary_and_out_of_range():
    inside = geo_service.check_geofence(
        19.9 / (geo_service.EARTH_RADIUS_METERS / 180 * 3.141592653589793),
        0.0,
        classroom_lat=0.0,
        classroom_lon=0.0,
        radius_meters=20,
    )
    assert inside <= 20

    with pytest.raises(ApiError) as excinfo:
        geo_service.check_geofence(
            20.1 / (geo_service.EARTH_RADIUS_METERS / 180 * 3.141592653589793),
            0.0,
            classroom_lat=0.0,
            classroom_lon=0.0,
            radius_meters=20,
        )
    assert excinfo.value.error_code == "OUT_OF_RANGE"
    assert excinfo.value.status_code == 403


def test_classroom_radius_overrides_global_default():
    classroom = SimpleNamespace(
        latitude=0.0, longitude=0.0, radius_meters=25.0
    )
    offset_25 = math.degrees(25.0 / geo_service.EARTH_RADIUS_METERS)
    offset_26 = math.degrees(26.0 / geo_service.EARTH_RADIUS_METERS)

    distance = geo_service.check_geofence(offset_25, 0.0, classroom=classroom)
    assert distance <= 25.0

    with pytest.raises(ApiError) as excinfo:
        geo_service.check_geofence(offset_26, 0.0, classroom=classroom)
    assert excinfo.value.error_code == "OUT_OF_RANGE"
    assert excinfo.value.details["allowed_radius_meters"] == 25.0


def test_low_gps_accuracy_is_rejected():
    with pytest.raises(ApiError) as excinfo:
        geo_service.validate_gps_accuracy(75)
    assert excinfo.value.error_code == "LOW_GPS_ACCURACY"
    assert excinfo.value.status_code == 400
    assert "75m" in excinfo.value.message
