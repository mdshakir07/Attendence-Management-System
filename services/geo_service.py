import math

from flask import current_app, has_app_context

from config import Config
from errors import ApiError

EARTH_RADIUS_METERS = 6371000.0


def _setting(name):
    if has_app_context():
        return current_app.config[name]
    return getattr(Config, name)


def _as_float(value, field):
    try:
        return float(value)
    except (TypeError, ValueError) as error:
        raise ApiError(f"{field} must be a valid number.", 400, "INVALID_LOCATION") from error


def _validate_coordinate(latitude, longitude):
    if not -90 <= latitude <= 90:
        raise ApiError("Latitude must be between -90 and 90.", 400, "INVALID_LOCATION")
    if not -180 <= longitude <= 180:
        raise ApiError("Longitude must be between -180 and 180.", 400, "INVALID_LOCATION")


def haversine(lat1, lon1, lat2, lon2):
    lat1 = _as_float(lat1, "classroom latitude")
    lon1 = _as_float(lon1, "classroom longitude")
    lat2 = _as_float(lat2, "latitude")
    lon2 = _as_float(lon2, "longitude")
    _validate_coordinate(lat1, lon1)
    _validate_coordinate(lat2, lon2)

    lat1, lon1, lat2, lon2 = (
        math.radians(lat1),
        math.radians(lon1),
        math.radians(lat2),
        math.radians(lon2),
    )
    d_lat = lat2 - lat1
    d_lon = lon2 - lon1
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_METERS * math.asin(math.sqrt(a))


def validate_gps_accuracy(accuracy):
    accuracy = _as_float(accuracy, "accuracy")
    limit = float(_setting("MAX_GPS_ACCURACY_METERS"))
    if accuracy < 0:
        raise ApiError("GPS accuracy cannot be negative.", 400, "INVALID_LOCATION")
    if accuracy > limit:
        raise ApiError(
            f"GPS signal too weak (±{accuracy:.0f}m). "
            "Please move closer to a window and tap Refresh Location.",
            400,
            "LOW_GPS_ACCURACY",
            {"accuracy": accuracy, "max_accuracy": limit},
        )
    return accuracy


def check_geofence(
    lat,
    lon,
    classroom_lat=None,
    classroom_lon=None,
    radius_meters=None,
    classroom=None,
):
    if classroom is not None:
        classroom_lat = classroom.latitude
        classroom_lon = classroom.longitude
        radius_meters = classroom.radius_meters
    classroom_lat = _setting("CLASSROOM_LAT") if classroom_lat is None else classroom_lat
    classroom_lon = _setting("CLASSROOM_LON") if classroom_lon is None else classroom_lon
    radius = float(_setting("ALLOWED_RADIUS_METERS")) if radius_meters is None else float(radius_meters)
    if radius <= 0:
        raise ApiError("Configured classroom radius must be positive.", 500, "INVALID_CONFIG")

    distance = haversine(classroom_lat, classroom_lon, lat, lon)
    if distance > radius:
        raise ApiError(
            f"You are {distance:.0f}m away from the classroom (max allowed: {radius:.0f}m).",
            403,
            "OUT_OF_RANGE",
            {"distance_meters": round(distance, 2), "allowed_radius_meters": radius},
        )
    return distance
