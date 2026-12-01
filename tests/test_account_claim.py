import json

from models import Student, User, db


def test_face_verified_claim_creates_student_account(client, patched_cv):
    record = Student(
        roll_number="2024CS002",
        full_name="Legacy Student",
        face_encoding=json.dumps([0.0] * 128),
        consent_given=True,
    )
    db.session.add(record)
    db.session.commit()

    response = client.post(
        "/api/student/claim",
        json={
            "roll_number": "2024CS002",
            "email": "legacy@test.local",
            "password": "LegacyPass123!",
            "frames": ["one", "two", "three"],
        },
    )

    assert response.status_code == 201
    user = User.query.filter_by(email="legacy@test.local").first()
    assert user is not None
    assert user.role == "STUDENT"
    assert user.student_id == record.id
    assert user.check_password("LegacyPass123!")


def test_claim_rejects_unknown_student(client, patched_cv):
    response = client.post(
        "/api/student/claim",
        json={
            "roll_number": "999999",
            "email": "missing@test.local",
            "password": "LegacyPass123!",
            "frames": ["one", "two"],
        },
    )

    assert response.status_code == 404
    assert response.get_json()["error_code"] == "STUDENT_NOT_FOUND"
