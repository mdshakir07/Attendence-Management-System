from datetime import datetime, timezone

import jwt
import pytest

from errors import ApiError
from services import token_service


def tamper_payload(token):
    header, payload, signature = token.split(".")
    changed = ("a" if payload[0] != "a" else "b") + payload[1:]
    return f"{header}.{changed}.{signature}"


def test_generated_token_contains_classroom_and_short_ttl(app, classroom):
    token = token_service.generate_token(classroom.code, classroom.id)
    payload = jwt.decode(token, app.config["SECRET_KEY"], algorithms=["HS256"])

    assert payload["class_id"] == classroom.code
    assert payload["classroom_id"] == classroom.id
    assert payload["session_date"] == datetime.now(timezone.utc).date().isoformat()
    assert payload["jti"]
    assert payload["exp"] - payload["iat"] == app.config["QR_TTL_SECONDS"]


def test_token_from_another_session_is_rejected(app, classroom):
    token = token_service.generate_token(
        classroom.code, classroom.id, session_date="2000-01-01"
    )

    with app.app_context():
        with pytest.raises(ApiError) as excinfo:
            token_service.verify_token(token)
    assert excinfo.value.error_code == "QR_EXPIRED"


def test_tampered_token_is_rejected(app, classroom):
    token = token_service.generate_token(classroom.code, classroom.id)
    tampered = tamper_payload(token)

    with app.app_context():
        with pytest.raises(ApiError) as excinfo:
            token_service.verify_token(tampered)
    assert excinfo.value.error_code == "QR_EXPIRED"
