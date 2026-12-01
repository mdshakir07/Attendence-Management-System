import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from errors import ApiError
from services import crypto_service, face_service


def landmark(x, y):
    return SimpleNamespace(x=x, y=y)


def eye_points(open_eye):
    if open_eye:
        values = [(0, 0), (0.4, 0.3), (0.3, 0.25), (1, 0), (0.7, 0.25), (0.6, 0.3)]
    else:
        values = [(0, 0), (0.5, 0.02), (0.5, 0.02), (1, 0), (0.5, 0.02), (0.5, 0.02)]
    return values


def build_landmarks(open_eye):
    points = [landmark(0.5, 0.5) for _ in range(468)]
    for indices, values in (
        (face_service.LEFT_EYE, eye_points(open_eye)),
        (face_service.RIGHT_EYE, eye_points(open_eye)),
    ):
        for index, value in zip(indices, values):
            points[index] = landmark(*value)
    return points


def test_identical_embeddings_match_and_different_embeddings_do_not():
    first = [0.0] * 128
    same = [0.0] * 128
    different = [1.0] * 128
    assert face_service.embedding_distance(first, same) == 0.0
    assert face_service.embeddings_match(first, same)[0] is True
    assert face_service.embeddings_match(first, different)[0] is False
    assert face_service.embeddings_match(first, different)[1] > 0.45


def test_eye_aspect_ratio_detects_blink():
    open_ear = face_service.compute_ear(build_landmarks(True))
    closed_ear = face_service.compute_ear(build_landmarks(False))
    assert open_ear > closed_ear
    assert face_service.detect_blink([open_ear, closed_ear, open_ear]) is True
    assert face_service.detect_blink([open_ear, open_ear - 0.01, open_ear]) is False
    assert face_service.detect_blink([open_ear]) is False


def test_corrupted_or_blank_images_are_handled():
    with pytest.raises(ApiError) as excinfo:
        face_service.decode_frame("not-base64")
    assert excinfo.value.error_code == "INVALID_IMAGE"

    frame = np.zeros((120, 120, 3), dtype=np.uint8)
    success, buffer = cv2.imencode(".jpg", frame)
    assert success
    decoded = face_service.decode_frame(
        "data:image/jpeg;base64," + __import__("base64").b64encode(buffer.tobytes()).decode("ascii")
    )
    assert decoded.shape == frame.shape
    assert face_service.sharpness(decoded) < face_service._setting("MIN_SHARPNESS")


def test_no_face_and_multiple_faces_errors(monkeypatch):
    frame = np.zeros((120, 120, 3), dtype=np.uint8)
    monkeypatch.setattr(face_service, "detect_faces", lambda image: [])
    with pytest.raises(ApiError) as excinfo:
        face_service.require_single_face(frame)
    assert excinfo.value.error_code == "NO_FACE_DETECTED"

    monkeypatch.setattr(face_service, "detect_faces", lambda image: [np.zeros(15), np.zeros(15)])
    with pytest.raises(ApiError) as excinfo:
        face_service.require_single_face(frame)
    assert excinfo.value.error_code == "MULTIPLE_FACES"


def test_face_encoding_encryption_round_trip(app):
    values = [round(index / 1000, 4) for index in range(128)]
    stored = crypto_service.encrypt_encoding(values)

    assert stored.startswith(crypto_service.PREFIX)
    legacy_stored = stored.replace(
        crypto_service.PREFIX, crypto_service.LEGACY_PREFIX, 1
    )
    assert crypto_service.decrypt_encoding(legacy_stored) == values
    assert "0.001" not in stored
    assert crypto_service.decrypt_encoding(stored) == values
    assert crypto_service.decrypt_encoding(json.dumps(values)) == values
