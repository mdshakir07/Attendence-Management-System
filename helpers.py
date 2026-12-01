from datetime import datetime

from flask_login import current_user

from errors import ApiError
from models import Classroom, Student, db


def teacher_classrooms():
    return Classroom.query.filter_by(teacher_id=current_user.teacher_id).order_by(Classroom.code).all()


def require_teacher_classroom(code, active_only=False):
    if not code:
        raise ApiError("A class_id is required.", 400, "MISSING_CLASS")
    query = Classroom.query.filter_by(code=code, teacher_id=current_user.teacher_id)
    if active_only:
        query = query.filter_by(is_active=True)
    classroom = query.first()
    if not classroom:
        raise ApiError(
            f"Class {code} was not found or is not assigned to you.", 404, "CLASSROOM_NOT_FOUND"
        )
    return classroom


def require_current_student():
    student = db.session.get(Student, current_user.student_id) if current_user.student_id else None
    if not student:
        raise ApiError("Your student profile is not linked to this account.", 403, "FORBIDDEN")
    return student


def classroom_from_token(payload):
    classroom = None
    if payload.get("classroom_id"):
        classroom = db.session.get(Classroom, payload["classroom_id"])
    if classroom is None and payload.get("class_id"):
        classroom = Classroom.query.filter_by(code=payload["class_id"], is_active=True).first()
    if classroom is None or not classroom.is_active:
        raise ApiError(
            "This QR code is no longer valid. Scan the live classroom QR code again.",
            401,
            "QR_EXPIRED",
        )
    return classroom


def parse_date(value):
    if not value:
        raise ApiError("A date query parameter is required (YYYY-MM-DD).", 400, "MISSING_DATE")
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as error:
        raise ApiError("Date must be in YYYY-MM-DD format.", 400, "INVALID_DATE") from error
