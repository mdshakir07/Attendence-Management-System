from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from flask import current_app, has_app_context

from config import Config
from errors import ApiError


def _setting(name):
    if has_app_context():
        return current_app.config[name]
    return getattr(Config, name)


def _utc_date():
    return datetime.now(timezone.utc).date().isoformat()


def generate_token(class_id, classroom_id=None, session_date=None, ttl_seconds=None):
    now = datetime.now(timezone.utc)
    ttl = int(_setting("QR_TTL_SECONDS")) if ttl_seconds is None else int(ttl_seconds)
    payload = {
        "class_id": str(class_id),
        "classroom_id": classroom_id,
        "session_date": session_date or _utc_date(),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
        "jti": uuid4().hex,
    }
    return jwt.encode(payload, _setting("SECRET_KEY"), algorithm=_setting("JWT_ALGORITHM"))


def verify_token(token):
    if not token or not isinstance(token, str):
        raise ApiError(
            "This QR code has expired. Please scan the live QR code on the classroom screen again.",
            401,
            "QR_EXPIRED",
        )
    try:
        payload = jwt.decode(
            token,
            _setting("SECRET_KEY"),
            algorithms=[_setting("JWT_ALGORITHM")],
            options={"require": ["class_id", "iat", "exp", "jti"]},
        )
    except jwt.ExpiredSignatureError as error:
        raise ApiError(
            "This QR code has expired. Please scan the live QR code on the classroom screen again.",
            401,
            "QR_EXPIRED",
        ) from error
    except jwt.InvalidTokenError as error:
        raise ApiError(
            "This QR code is invalid or has been tampered with. Scan the live classroom QR code.",
            401,
            "QR_EXPIRED",
        ) from error

    if payload.get("session_date") != _utc_date():
        raise ApiError(
            "This QR code is from another session. Scan the live classroom QR code.",
            401,
            "QR_EXPIRED",
        )
    return payload
