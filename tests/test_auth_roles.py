from datetime import datetime, timezone

from models import User


def test_guest_is_redirected_to_login(client):
    teacher_page = client.get("/teacher/dashboard")
    student_page = client.get("/student/dashboard")

    assert teacher_page.status_code == 302
    assert "/login" in teacher_page.headers["Location"]
    assert student_page.status_code == 302
    assert "/login" in student_page.headers["Location"]


def test_dashboard_redirects_by_role(client, teacher_client, student_client):
    assert "/login" in client.get("/dashboard").headers["Location"]
    assert teacher_client.get("/dashboard").headers["Location"].endswith("/teacher/dashboard")
    assert student_client.get("/dashboard").headers["Location"].endswith("/student/dashboard")


def test_student_cannot_access_teacher_pages_and_apis(student_client):
    date = datetime.now(timezone.utc).date().isoformat()

    assert student_client.get("/teacher/dashboard").status_code in {302, 403}
    assert student_client.get("/instructor/qr?class_id=CS101").status_code in {302, 403}

    token_response = student_client.get("/api/qr-token?class_id=CS101")
    export_response = student_client.get(f"/api/export/excel?date={date}")
    students_response = student_client.get("/api/students")

    assert token_response.status_code == 403
    assert token_response.get_json()["error_code"] == "FORBIDDEN"
    assert export_response.status_code == 403
    assert students_response.status_code == 403


def test_teacher_cannot_access_student_pages_and_apis(teacher_client):
    assert teacher_client.get("/student/dashboard").status_code in {302, 403}
    response = teacher_client.get("/api/student/me")
    assert response.status_code == 403
    assert response.get_json()["error_code"] == "FORBIDDEN"


def test_nav_tabs_are_role_specific(teacher_client, student_client):
    teacher_html = teacher_client.get("/teacher/dashboard").get_data(as_text=True)
    student_html = student_client.get("/student/dashboard").get_data(as_text=True)

    assert "Teacher Dashboard" in teacher_html
    assert "Live QR" in teacher_html
    assert "Student Dashboard" not in teacher_html

    assert "Student Dashboard" in student_html
    assert "Check-in" in student_html
    assert "Live QR" not in student_html


def test_login_rejects_wrong_password(client, teacher):
    assert User.query.filter_by(email=teacher.email).first().role == "TEACHER"
    response = client.post(
        "/login", data={"email": teacher.email, "password": "wrong-password"}
    )
    assert response.status_code == 401
    assert "Invalid email or password" in response.get_data(as_text=True)
