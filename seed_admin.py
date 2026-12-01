import argparse
import os

from app import create_app
from config import Config
from models import Classroom, Teacher, User, db

WEAK_PASSWORDS = {"", "change-me", "password", "teacher123", "admin123"}


def ensure_classroom(class_id, teacher_id):
    classroom = Classroom.query.filter_by(code=class_id).first()
    if classroom:
        created = False
        if classroom.teacher_id is None:
            classroom.teacher_id = teacher_id
    else:
        created = True
        classroom = Classroom(
            code=class_id,
            name=class_id,
            latitude=Config.CLASSROOM_LAT,
            longitude=Config.CLASSROOM_LON,
            radius_meters=Config.ALLOWED_RADIUS_METERS,
            is_active=True,
            teacher_id=teacher_id,
        )
    db.session.add(classroom)
    db.session.flush()
    return classroom, created


def ensure_teacher(email, password, full_name):
    if not email or "@" not in email:
        raise SystemExit("Provide a valid teacher email with --email or TEACHER_EMAIL.")
    if password in WEAK_PASSWORDS or len(password) < 8:
        raise SystemExit("Teacher password must be at least 8 characters and not a known default.")

    email = email.strip().lower()
    teacher = Teacher.query.filter_by(email=email).first()
    if not teacher:
        teacher = Teacher(full_name=full_name, email=email)
        db.session.add(teacher)
        db.session.flush()
    else:
        teacher.full_name = full_name

    user = User.query.filter_by(email=email).first()
    if user and user.role != "TEACHER":
        raise SystemExit(f"{email} is already registered with the {user.role} role.")
    if not user:
        user = User(email=email, role="TEACHER", teacher_id=teacher.id)
        db.session.add(user)
    user.teacher_id = teacher.id
    user.is_active = True
    user.set_password(password)
    return user


def main():
    parser = argparse.ArgumentParser(description="Create an instructor account and default classroom.")
    parser.add_argument("--email", default=os.getenv("TEACHER_EMAIL", Config.TEACHER_EMAIL))
    parser.add_argument("--password", default=os.getenv("TEACHER_PASSWORD", Config.TEACHER_PASSWORD))
    parser.add_argument("--name", default=os.getenv("TEACHER_FULL_NAME", Config.TEACHER_FULL_NAME))
    parser.add_argument("--class-id", default=Config.DEFAULT_CLASS_ID)
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        user = ensure_teacher(args.email, args.password, args.name)
        classroom, created = ensure_classroom(args.class_id, user.teacher_id)
        for orphan in Classroom.query.filter_by(teacher_id=None).all():
            orphan.teacher_id = user.teacher_id
        db.session.commit()
        print(f"Teacher ready: {user.email} ({args.name})")
        print(f"Classroom ready: {classroom.code} ({'created' if created else 'existing'})")
        print("Teacher login: /login")
        print("Teacher dashboard: /teacher/dashboard")


if __name__ == "__main__":
    main()
