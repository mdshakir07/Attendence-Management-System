from datetime import datetime, timezone

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Teacher(db.Model):
    __tablename__ = "teachers"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    classrooms = db.relationship(
        "Classroom", backref="teacher", lazy=True, cascade="all, delete-orphan"
    )


class Student(db.Model):
    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)
    roll_number = db.Column(db.String(64), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False)
    face_encoding = db.Column(db.Text, nullable=False)
    consent_given = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    attendance_logs = db.relationship(
        "AttendanceLog", backref="student", lazy=True, cascade="all, delete-orphan"
    )


class User(db.Model, UserMixin):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('TEACHER', 'STUDENT')", name="ck_users_role"),
    )

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(16), nullable=False, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    teacher_id = db.Column(
        db.Integer, db.ForeignKey("teachers.id"), nullable=True, unique=True, index=True
    )
    student_id = db.Column(
        db.Integer, db.ForeignKey("students.id"), nullable=True, unique=True, index=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    last_login_at = db.Column(db.DateTime, nullable=True)

    teacher = db.relationship(
        "Teacher", backref=db.backref("user", uselist=False), uselist=False
    )
    student = db.relationship(
        "Student", backref=db.backref("user", uselist=False), uselist=False
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_teacher(self):
        return self.role == "TEACHER"

    @property
    def is_student(self):
        return self.role == "STUDENT"

    @property
    def display_name(self):
        if self.teacher:
            return self.teacher.full_name
        if self.student:
            return self.student.full_name
        return self.email


class Classroom(db.Model):
    __tablename__ = "classrooms"
    __table_args__ = (
        CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_classrooms_latitude"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_classrooms_longitude"),
        CheckConstraint("radius_meters > 0", name="ck_classrooms_radius"),
    )

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey("teachers.id"), nullable=True, index=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    radius_meters = db.Column(db.Float, nullable=False, default=20.0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)


class AttendanceLog(db.Model):
    __tablename__ = "attendance_logs"
    __table_args__ = (
        db.UniqueConstraint(
            "roll_number", "attendance_date", name="uq_attendance_roll_date"
        ),
        db.Index("ix_attendance_class_date", "class_id", "attendance_date"),
        CheckConstraint("status IN ('PRESENT', 'ABSENT')", name="ck_attendance_status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id"), nullable=False)
    roll_number = db.Column(db.String(64), nullable=False, index=True)
    class_id = db.Column(db.String(64), nullable=False, index=True)
    classroom_id = db.Column(
        db.Integer, db.ForeignKey("classrooms.id"), nullable=True, index=True
    )
    attendance_date = db.Column(db.Date, nullable=False)
    attendance_time = db.Column(db.Time, nullable=False)
    face_confidence = db.Column(db.Float, nullable=False)
    distance_meters = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(16), nullable=False, default="PRESENT")
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
