from datetime import datetime, timezone

from models import AttendanceLog
from services.token_service import generate_token


def attendance_payload(token):
    return {
        "token": token,
        "roll_number": "2024CS001",
        "frames": ["one", "two", "three"],
        "lat": 28.6139,
        "lon": 77.2090,
        "accuracy": 10.0,
    }


def test_teacher_dashboard_shows_class_and_checkins(teacher_client, student_client, patched_cv, classroom):
    token = generate_token(classroom.code, classroom.id)
    student_client.post("/api/attend", json=attendance_payload(token))
    date = datetime.now(timezone.utc).date().isoformat()

    response = teacher_client.get(f"/teacher/dashboard?class_id=CS101&date={date}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Teacher Dashboard" in html
    assert "CS101" in html
    assert "2024CS001" in html
    assert "Geofence settings" in html


def test_student_dashboard_shows_own_status_only(student_client, patched_cv, classroom):
    token = generate_token(classroom.code, classroom.id)
    student_client.post("/api/attend", json=attendance_payload(token))

    response = student_client.get("/student/dashboard")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Student Dashboard" in html
    assert "Marked" in html
    assert "CS101" in html
    assert AttendanceLog.query.count() == 1


def test_teacher_can_update_per_classroom_geofence(teacher_client, classroom):
    response = teacher_client.put(
        f"/api/classrooms/{classroom.id}",
        json={
            "name": "Room 101",
            "latitude": 28.6140,
            "longitude": 77.2091,
            "radius_meters": 35.0,
            "is_active": True,
        },
    )

    assert response.status_code == 200
    assert response.get_json()["classroom"]["radius_meters"] == 35.0
    assert classroom.radius_meters == 35.0
    assert classroom.name == "Room 101"


def test_student_api_returns_only_own_attendance(student_client, patched_cv, classroom):
    token = generate_token(classroom.code, classroom.id)
    student_client.post("/api/attend", json=attendance_payload(token))

    response = student_client.get("/api/student/attendance")
    payload = response.get_json()

    assert response.status_code == 200
    assert len(payload["attendance"]) == 1
    assert payload["attendance"][0]["roll_number"] == "2024CS001"
