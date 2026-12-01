from datetime import datetime, timezone
from io import BytesIO

from openpyxl import load_workbook

from models import AttendanceLog, Student, User
from services import export_service
from services.token_service import generate_token


def tamper_payload(token):
    header, payload, signature = token.split(".")
    changed = ("a" if payload[0] != "a" else "b") + payload[1:]
    return f"{header}.{changed}.{signature}"


def attendance_payload(token, roll_number="2024CS001"):
    return {
        "token": token,
        "roll_number": roll_number,
        "frames": ["frame-one", "frame-two", "frame-three"],
        "lat": 28.6139,
        "lon": 77.2090,
        "accuracy": 12.0,
    }


def test_duplicate_attendance_returns_409_without_second_row(
    student_client, student, valid_token, patched_cv
):
    first = student_client.post("/api/attend", json=attendance_payload(valid_token))
    second = student_client.post("/api/attend", json=attendance_payload(valid_token))

    assert first.status_code == 201
    assert first.get_json()["success"] is True
    assert second.status_code == 409
    assert second.get_json()["error_code"] == "ALREADY_MARKED"
    assert "already marked" in second.get_json()["message"].lower()
    assert AttendanceLog.query.count() == 1


def test_expired_qr_token_is_rejected(student_client, student, patched_cv, classroom):
    expired = generate_token(classroom.code, classroom.id, ttl_seconds=-60)
    response = student_client.post("/api/attend", json=attendance_payload(expired))

    assert response.status_code == 401
    assert response.get_json()["error_code"] == "QR_EXPIRED"
    assert AttendanceLog.query.count() == 0


def test_tampered_qr_token_is_rejected(student_client, student, valid_token, patched_cv):
    tampered = tamper_payload(valid_token)
    response = student_client.post("/api/attend", json=attendance_payload(tampered))

    assert response.status_code == 401
    assert response.get_json()["error_code"] == "QR_EXPIRED"
    assert AttendanceLog.query.count() == 0


def test_low_gps_accuracy_is_rejected(student_client, student, valid_token, patched_cv):
    payload = attendance_payload(valid_token)
    payload["accuracy"] = 80.0
    response = student_client.post("/api/attend", json=payload)

    assert response.status_code == 400
    assert response.get_json()["error_code"] == "LOW_GPS_ACCURACY"
    assert AttendanceLog.query.count() == 0


def test_roll_mismatch_is_rejected(student_client, student, valid_token, patched_cv):
    payload = attendance_payload(valid_token, roll_number="2024CS999")
    response = student_client.post("/api/attend", json=payload)

    assert response.status_code == 403
    assert response.get_json()["error_code"] == "ROLL_MISMATCH"
    assert AttendanceLog.query.count() == 0


def test_excel_export_returns_valid_workbook(
    student_client, teacher_client, student, valid_token, patched_cv
):
    student_client.post("/api/attend", json=attendance_payload(valid_token))
    report_date = datetime.now(timezone.utc).date().isoformat()

    response = teacher_client.get(f"/api/export/excel?date={report_date}&class_id=CS101")

    assert response.status_code == 200
    assert response.data[:2] == b"PK"
    assert "spreadsheetml.sheet" in response.content_type
    assert f"attendance_{report_date}.xlsx" in response.headers["Content-Disposition"]

    workbook = load_workbook(BytesIO(response.data))
    sheet = workbook.active
    headers = [cell.value for cell in sheet[1]]
    assert headers == export_service.HEADERS
    assert sheet.cell(row=2, column=1).value == "2024CS001"
    assert sheet.cell(row=2, column=8).value == "PRESENT"


def test_registration_stores_encrypted_face_encoding_and_user(client, patched_cv):
    response = client.post(
        "/api/register",
        json={
            "full_name": "Encrypted Student",
            "roll_number": "2024CS099",
            "email": "encrypted@test.local",
            "password": "StudentPass123!",
            "consent": True,
            "image": "data:image/jpeg;base64,ZmFrZQ==",
        },
    )

    assert response.status_code == 201
    student = Student.query.filter_by(roll_number="2024CS099").first()
    assert student.face_encoding.startswith("enc:")
    user = User.query.filter_by(email="encrypted@test.local").first()
    assert user.role == "STUDENT"
    assert user.student_id == student.id
    assert user.check_password("StudentPass123!")


def test_duplicate_email_is_rejected(client, student, patched_cv):
    payload = {
        "full_name": "Duplicate Email",
        "roll_number": "2024CS100",
        "email": "student@test.local",
        "password": "StudentPass123!",
        "consent": True,
        "image": "data:image/jpeg;base64,ZmFrZQ==",
    }
    response = client.post("/api/register", json=payload)

    assert response.status_code == 409
    assert response.get_json()["error_code"] == "DUPLICATE_EMAIL"


def test_qr_token_endpoint_requires_teacher(client, teacher_client, classroom):
    denied = client.get("/api/qr-token?class_id=CS101")
    allowed = teacher_client.get("/api/qr-token?class_id=CS101")

    assert denied.status_code in {401, 302}
    assert allowed.status_code == 200
    payload = allowed.get_json()
    assert payload["success"] is True
    assert payload["expires_in"] == 90
    assert payload["classroom_id"] == classroom.id
    assert "/attend?token=" in payload["url"]
