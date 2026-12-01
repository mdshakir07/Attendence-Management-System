import argparse
import base64
import math
import os
import random

from app import create_app
from config import Config
from models import AttendanceLog, Classroom, Student, User, db, utc_now
from services import crypto_service, face_service, token_service

DEMO_STUDENTS = [
    ("2024CS001", "Aarav Sharma"),
    ("2024CS002", "Neha Verma"),
    ("2024CS003", "Rohan Iyer"),
]


def placeholder_encoding(seed):
    generator = random.Random(seed)
    values = [generator.uniform(-1.0, 1.0) for _ in range(128)]
    magnitude = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / magnitude for value in values]


def parse_face_paths(items):
    paths = {}
    for item in items:
        if "=" not in item:
            raise SystemExit(f"Invalid --faces entry '{item}'. Use ROLL=path/to/selfie.jpg")
        roll, path = item.split("=", 1)
        paths[roll.strip()] = path.strip()
    return paths


def ensure_classroom(class_id):
    classroom = Classroom.query.filter_by(code=class_id).first()
    if classroom:
        return classroom
    classroom = Classroom(
        code=class_id,
        name=class_id,
        latitude=Config.CLASSROOM_LAT,
        longitude=Config.CLASSROOM_LON,
        radius_meters=Config.ALLOWED_RADIUS_METERS,
        is_active=True,
    )
    db.session.add(classroom)
    db.session.flush()
    return classroom


def main():
    parser = argparse.ArgumentParser(description="Seed demo students and attendance rows.")
    parser.add_argument(
        "--faces",
        nargs="*",
        default=[],
        metavar="ROLL=PATH",
        help="Use a real selfie to build the embedding for a seeded roll number.",
    )
    parser.add_argument("--no-attendance", action="store_true", help="Skip sample attendance rows.")
    parser.add_argument("--class-id", default=Config.DEFAULT_CLASS_ID, help="Class identifier to seed.")
    parser.add_argument(
        "--student-password",
        default=os.getenv("DEMO_STUDENT_PASSWORD", "StudentPass123!"),
        help="Password for generated demo student accounts.",
    )
    args = parser.parse_args()

    face_paths = parse_face_paths(args.faces)
    app = create_app()

    with app.app_context():
        classroom = ensure_classroom(args.class_id)
        created = []
        for seed, (roll_number, full_name) in enumerate(DEMO_STUDENTS, start=1):
            student = Student.query.filter_by(roll_number=roll_number).first()
            if not student:
                if roll_number in face_paths:
                    with open(face_paths[roll_number], "rb") as image_file:
                        encoded = base64.b64encode(image_file.read()).decode("ascii")
                    encoding = face_service.prepare_enrollment(
                        "data:image/jpeg;base64," + encoded
                    )["face_encoding"]
                    source = "real selfie"
                else:
                    encoding = placeholder_encoding(seed)
                    source = "placeholder"
                student = Student(
                    roll_number=roll_number,
                    full_name=full_name,
                    face_encoding=crypto_service.encrypt_encoding(encoding),
                    consent_given=True,
                )
                db.session.add(student)
                db.session.flush()
                created.append((roll_number, source))

            email = f"{roll_number.lower()}@student.local"
            if not User.query.filter_by(email=email).first():
                user = User(email=email, role="STUDENT", student_id=student.id)
                user.set_password(args.student_password)
                db.session.add(user)

        db.session.commit()

        now = utc_now()
        if not args.no_attendance:
            for roll_number, _ in DEMO_STUDENTS:
                student = Student.query.filter_by(roll_number=roll_number).first()
                existing = AttendanceLog.query.filter_by(
                    roll_number=roll_number, attendance_date=now.date()
                ).first()
                if existing:
                    continue
                db.session.add(
                    AttendanceLog(
                        student_id=student.id,
                        roll_number=roll_number,
                        class_id=classroom.code,
                        classroom_id=classroom.id,
                        attendance_date=now.date(),
                        attendance_time=now.time().replace(microsecond=0),
                        face_confidence=round(random.uniform(0.86, 0.98), 4),
                        distance_meters=round(random.uniform(1.0, 12.0), 2),
                        status="PRESENT",
                    )
                )
            db.session.commit()

        token = token_service.generate_token(classroom.code, classroom.id)
        print(f"Created: {', '.join(f'{roll} ({source})' for roll, source in created) or 'nothing new'}")
        demo_logins = ", ".join(
            roll.lower() + "@student.local" for roll, _ in DEMO_STUDENTS
        )
        print(f"Demo student logins: {demo_logins}")
        print(f"Demo student password: {args.student_password}")
        print(f"Check-in URL path: /attend?token={token}")
        print(f"Instructor QR: /instructor/qr?class_id={classroom.code}")
        print(f"Excel export: /api/export/excel?date={now.date().isoformat()}&class_id={classroom.code}")
        print("Run seed_admin.py first to create a teacher login.")
        print("Prefix URLs with http://localhost:5000 or your HTTPS tunnel hostname.")


if __name__ == "__main__":
    main()
