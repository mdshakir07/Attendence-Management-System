from datetime import datetime

from flask import Blueprint, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from auth import role_required
from helpers import require_current_student, teacher_classrooms
from models import AttendanceLog, Student, db, utc_now

dashboards = Blueprint("dashboards", __name__)


@dashboards.get("/dashboard")
@login_required
def dashboard():
    if current_user.is_teacher:
        return redirect(url_for("dashboards.teacher_dashboard"))
    return redirect(url_for("dashboards.student_dashboard"))


@dashboards.get("/teacher/dashboard")
@role_required("TEACHER")
def teacher_dashboard():
    classrooms = teacher_classrooms()
    selected_code = request.args.get("class_id") or (classrooms[0].code if classrooms else None)
    selected = next((item for item in classrooms if item.code == selected_code), None)

    date_string = request.args.get("date") or utc_now().date().isoformat()
    try:
        report_date = datetime.strptime(date_string, "%Y-%m-%d").date()
    except ValueError:
        report_date = utc_now().date()
        date_string = report_date.isoformat()

    logs = []
    if selected:
        logs = (
            db.session.query(AttendanceLog, Student)
            .filter(
                AttendanceLog.student_id == Student.id,
                AttendanceLog.class_id == selected.code,
                AttendanceLog.attendance_date == report_date,
            )
            .order_by(AttendanceLog.attendance_time)
            .all()
        )

    return render_template(
        "teacher/dashboard.html",
        classrooms=classrooms,
        selected=selected,
        date_string=date_string,
        logs=logs,
        student_count=Student.query.count(),
    )


@dashboards.get("/student/dashboard")
@role_required("STUDENT")
def student_dashboard():
    student = require_current_student()
    today = utc_now().date()
    today_log = AttendanceLog.query.filter_by(
        student_id=student.id, attendance_date=today
    ).first()
    history = (
        AttendanceLog.query.filter_by(student_id=student.id)
        .order_by(AttendanceLog.attendance_date.desc(), AttendanceLog.attendance_time.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "student/dashboard.html",
        student=student,
        today_log=today_log,
        history=history,
    )
