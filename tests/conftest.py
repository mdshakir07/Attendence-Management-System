import json

import pytest

from app import create_app
from config import TestConfig
from models import AttendanceLog, Classroom, Student, Teacher, User, db
from services.token_service import generate_token

TEACHER_PASSWORD = "TeacherPass123!"
STUDENT_PASSWORD = "StudentPass123!"


@pytest.fixture
def app():
    application = create_app(TestConfig)
    with application.app_context():
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def teacher(app):
    record = Teacher(full_name="Test Teacher", email="teacher@test.local")
    db.session.add(record)
    db.session.flush()
    user = User(email=record.email, role="TEACHER", teacher_id=record.id)
    user.set_password(TEACHER_PASSWORD)
    db.session.add(user)
    db.session.commit()
    return record


@pytest.fixture
def classroom(app, teacher):
    record = Classroom(
        code="CS101",
        name="Test Classroom",
        teacher_id=teacher.id,
        latitude=28.6139,
        longitude=77.2090,
        radius_meters=20.0,
        is_active=True,
    )
    db.session.add(record)
    db.session.commit()
    return record


@pytest.fixture
def student(app):
    record = Student(
        roll_number="2024CS001",
        full_name="Test Student",
        face_encoding=json.dumps([0.0] * 128),
        consent_given=True,
    )
    db.session.add(record)
    db.session.flush()
    user = User(email="student@test.local", role="STUDENT", student_id=record.id)
    user.set_password(STUDENT_PASSWORD)
    db.session.add(user)
    db.session.commit()
    return record


@pytest.fixture
def valid_token(app, classroom):
    return generate_token(classroom.code, classroom.id)


@pytest.fixture
def teacher_client(app, teacher):
    authenticated = app.test_client()
    response = authenticated.post(
        "/login", data={"email": teacher.email, "password": TEACHER_PASSWORD}
    )
    assert response.status_code == 302
    return authenticated


@pytest.fixture
def student_client(app, student):
    authenticated = app.test_client()
    response = authenticated.post(
        "/login", data={"email": student.user.email, "password": STUDENT_PASSWORD}
    )
    assert response.status_code == 302
    return authenticated


@pytest.fixture
def patched_cv(monkeypatch):
    import routes

    monkeypatch.setattr(
        routes.face_service,
        "prepare_enrollment",
        lambda image_data: {"frame": object(), "face_encoding": [0.0] * 128, "sharpness": 120.0},
    )
    monkeypatch.setattr(
        routes.face_service,
        "check_liveness",
        lambda frames: {
            "frame": object(),
            "face_box": None,
            "method": "active_blink",
            "blink_detected": True,
            "ears": [0.3, 0.0, 0.3],
        },
    )
    monkeypatch.setattr(
        routes.face_service, "extract_embedding", lambda frame, face_box=None: [0.0] * 128
    )
    monkeypatch.setattr(routes.geo_service, "check_geofence", lambda lat, lon, **kwargs: 5.0)


@pytest.fixture
def clean_attendance(app):
    yield
    db.session.query(AttendanceLog).delete()
    db.session.commit()
