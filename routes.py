import base64
from io import BytesIO

import qrcode
from flask import (
    Blueprint,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from auth import role_required
from errors import ApiError
from helpers import (
    classroom_from_token,
    parse_date,
    require_current_student,
    require_teacher_classroom,
    teacher_classrooms,
)
from models import AttendanceLog, Classroom, Student, User, db, utc_now
from security import limiter
from services import crypto_service, export_service, face_service, geo_service, token_service

api = Blueprint("api", __name__)


def _payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Request body must be valid JSON.", 400, "INVALID_JSON")
    return data


def _required(data, fields):
    missing = [field for field in fields if field not in data or data[field] in (None, "")]
    if missing:
        raise ApiError(
            f"Missing required field(s): {', '.join(missing)}.",
            400,
            "MISSING_FIELDS",
            {"fields": missing},
        )


def _text(value, field):
    text = str(value).strip()
    if not text:
        raise ApiError(f"{field} cannot be empty.", 400, "INVALID_FIELD")
    return text


def _email(value):
    text = _text(value, "Email").lower()
    local, separator, domain = text.partition("@")
    if not separator or not local or "." not in domain:
        raise ApiError("Enter a valid email address.", 400, "INVALID_EMAIL")
    return text


def _password(value):
    text = _text(value, "Password")
    if len(text) < 8:
        raise ApiError("Password must be at least 8 characters.", 400, "WEAK_PASSWORD")
    return text


def _float_field(value, field):
    try:
        return float(value)
    except (TypeError, ValueError) as error:
        raise ApiError(f"{field} must be a valid number.", 400, "INVALID_FIELD") from error


def _student_payload(student):
    return {
        "id": student.id,
        "roll_number": student.roll_number,
        "full_name": student.full_name,
    }


def _attendance_payload(log):
    return {
        "id": log.id,
        "roll_number": log.roll_number,
        "class_id": log.class_id,
        "attendance_date": log.attendance_date.isoformat(),
        "attendance_time": log.attendance_time.strftime("%H:%M:%S"),
        "face_confidence": log.face_confidence,
        "distance_meters": log.distance_meters,
        "status": log.status,
    }


@api.get("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("dashboards.dashboard"))
    return redirect(url_for("api.register_page"))


@api.get("/register")
def register_page():
    return render_template("register.html")


@api.get("/claim-account")
def claim_page():
    return render_template("claim_account.html")


@api.post("/api/register")
def register_student():
    data = _payload()
    _required(data, ["full_name", "roll_number", "email", "password", "consent", "image"])
    if not data["consent"]:
        raise ApiError(
            "Explicit biometric consent is required before enrollment.", 400, "CONSENT_REQUIRED"
        )

    full_name = _text(data["full_name"], "Full name")
    roll_number = _text(data["roll_number"], "Roll number")
    email = _email(data["email"])
    password = _password(data["password"])

    if Student.query.filter_by(roll_number=roll_number).first():
        raise ApiError(
            f"Roll number {roll_number} is already registered.", 409, "DUPLICATE_ROLL"
        )
    if User.query.filter_by(email=email).first():
        raise ApiError(f"Email {email} is already registered.", 409, "DUPLICATE_EMAIL")

    enrollment = face_service.prepare_enrollment(data["image"])
    student = Student(
        roll_number=roll_number,
        full_name=full_name,
        face_encoding=crypto_service.encrypt_encoding(enrollment["face_encoding"]),
        consent_given=True,
    )
    db.session.add(student)
    db.session.flush()

    user = User(email=email, role="STUDENT", student_id=student.id)
    user.set_password(password)
    db.session.add(user)

    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        if Student.query.filter_by(roll_number=roll_number).first():
            raise ApiError(
                f"Roll number {roll_number} is already registered.", 409, "DUPLICATE_ROLL"
            ) from error
        if User.query.filter_by(email=email).first():
            raise ApiError(
                f"Email {email} is already registered.", 409, "DUPLICATE_EMAIL"
            ) from error
        raise

    return jsonify(
        success=True,
        message=f"{full_name} enrolled successfully. Please log in to mark attendance.",
        student=_student_payload(student),
    ), 201


@api.post("/api/student/claim")
def claim_student_account():
    data = _payload()
    _required(data, ["roll_number", "email", "password", "frames"])
    roll_number = _text(data["roll_number"], "Roll number")
    email = _email(data["email"])
    password = _password(data["password"])

    student = Student.query.filter_by(roll_number=roll_number).first()
    if not student:
        raise ApiError(
            f"No registered student found for roll number {roll_number}.",
            404,
            "STUDENT_NOT_FOUND",
        )
    if student.user:
        raise ApiError("An account already exists for this roll number.", 409, "ACCOUNT_EXISTS")
    if User.query.filter_by(email=email).first():
        raise ApiError(f"Email {email} is already registered.", 409, "DUPLICATE_EMAIL")

    liveness = face_service.check_liveness(data["frames"])
    stored_encoding = crypto_service.decrypt_encoding(student.face_encoding)
    live_encoding = face_service.extract_embedding(liveness["frame"], liveness["face_box"])
    matched, _ = face_service.embeddings_match(stored_encoding, live_encoding)
    if not matched:
        raise ApiError(
            "Face verification failed. Ensure you entered the correct Roll Number.",
            401,
            "FACE_MISMATCH",
        )

    user = User(email=email, role="STUDENT", student_id=student.id)
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ApiError(
            f"Email {email} is already registered.", 409, "DUPLICATE_EMAIL"
        ) from error

    return jsonify(
        success=True,
        message="Student account created successfully. Please log in.",
        student=_student_payload(student),
    ), 201


@api.get("/instructor/qr")
@role_required("TEACHER")
def instructor_qr_page():
    requested = request.args.get("class_id")
    if requested:
        classroom = require_teacher_classroom(requested, active_only=True)
    else:
        classroom = (
            Classroom.query.filter_by(
                teacher_id=current_user.teacher_id, is_active=True
            ).first()
        )
        if not classroom:
            raise ApiError(
                "Create an active classroom before generating a QR code.", 400, "NO_CLASSROOM"
            )

    token = token_service.generate_token(classroom.code, classroom.id)
    url = url_for("api.attend_page", token=token, _external=True)
    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=3
    )
    qr.add_data(url)
    qr.make(fit=True)
    buffer = BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    qr_data_uri = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")

    return render_template(
        "instructor_qr.html",
        token=token,
        qr_data_uri=qr_data_uri,
        url=url,
        class_id=classroom.code,
        expires_in=int(current_app.config["QR_TTL_SECONDS"]),
    )


@api.get("/api/qr-token")
@limiter.limit("30 per minute")
@role_required("TEACHER")
def qr_token():
    requested = request.args.get("class_id")
    if requested:
        classroom = require_teacher_classroom(requested, active_only=True)
    else:
        classroom = (
            Classroom.query.filter_by(
                teacher_id=current_user.teacher_id, is_active=True
            ).first()
        )
        if not classroom:
            raise ApiError(
                "Create an active classroom before generating a QR code.", 400, "NO_CLASSROOM"
            )

    token = token_service.generate_token(classroom.code, classroom.id)
    return jsonify(
        success=True,
        token=token,
        url=url_for("api.attend_page", token=token, _external=True),
        class_id=classroom.code,
        classroom_id=classroom.id,
        radius_meters=classroom.radius_meters,
        expires_in=int(current_app.config["QR_TTL_SECONDS"]),
    )


@api.get("/attend")
@role_required("STUDENT")
def attend_page():
    token = request.args.get("token", "")
    allowed_radius = float(current_app.config["ALLOWED_RADIUS_METERS"])
    if token:
        try:
            payload = token_service.verify_token(token)
            classroom = classroom_from_token(payload)
            allowed_radius = classroom.radius_meters
        except ApiError:
            pass
    return render_template(
        "attend.html", token=token, allowed_radius=allowed_radius
    )


@api.post("/api/attend")
@limiter.limit("20 per minute")
@role_required("STUDENT")
def mark_attendance():
    data = _payload()
    _required(data, ["token", "roll_number", "frames", "lat", "lon", "accuracy"])

    token_payload = token_service.verify_token(data["token"])
    classroom = classroom_from_token(token_payload)
    student = require_current_student()
    roll_number = _text(data["roll_number"], "Roll number")
    if roll_number != student.roll_number:
        raise ApiError(
            "The roll number does not match the logged-in student account.",
            403,
            "ROLL_MISMATCH",
        )

    geo_service.validate_gps_accuracy(data["accuracy"])
    liveness = face_service.check_liveness(data["frames"])

    stored_encoding = crypto_service.decrypt_encoding(student.face_encoding)
    live_encoding = face_service.extract_embedding(liveness["frame"], liveness["face_box"])
    matched, distance = face_service.embeddings_match(stored_encoding, live_encoding)
    if not matched:
        raise ApiError(
            "Face verification failed. Ensure you entered the correct Roll Number.",
            401,
            "FACE_MISMATCH",
            {"distance": round(distance, 4)},
        )

    distance_meters = geo_service.check_geofence(
        data["lat"], data["lon"], classroom=classroom
    )
    now = utc_now()
    log = AttendanceLog(
        student_id=student.id,
        roll_number=roll_number,
        class_id=classroom.code,
        classroom_id=classroom.id,
        attendance_date=now.date(),
        attendance_time=now.time().replace(microsecond=0),
        face_confidence=round(max(0.0, 1.0 - distance), 4),
        distance_meters=round(distance_meters, 2),
        status="PRESENT",
    )
    db.session.add(log)

    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        existing = AttendanceLog.query.filter_by(
            roll_number=roll_number, attendance_date=now.date()
        ).first()
        existing_time = existing.attendance_time.strftime("%H:%M:%S") if existing else "unknown"
        raise ApiError(
            f"Attendance already marked today at {existing_time}.",
            409,
            "ALREADY_MARKED",
            {"existing_time": existing_time},
        ) from error

    return jsonify(
        success=True,
        message=f"Attendance marked for {student.full_name}.",
        attendance={
            "roll_number": roll_number,
            "class_id": classroom.code,
            "date": now.date().isoformat(),
            "time": log.attendance_time.strftime("%H:%M:%S"),
            "face_confidence": log.face_confidence,
            "distance_meters": log.distance_meters,
            "liveness_method": liveness["method"],
        },
    ), 201


@api.get("/api/student/me")
@role_required("STUDENT")
def student_me():
    student = require_current_student()
    today = utc_now().date()
    today_log = AttendanceLog.query.filter_by(
        student_id=student.id, attendance_date=today
    ).first()
    return jsonify(
        success=True,
        student=_student_payload(student),
        today_status={
            "marked": today_log is not None,
            "attendance": _attendance_payload(today_log) if today_log else None,
        },
    )


@api.get("/api/student/attendance")
@role_required("STUDENT")
def student_attendance():
    student = require_current_student()
    logs = (
        AttendanceLog.query.filter_by(student_id=student.id)
        .order_by(AttendanceLog.attendance_date.desc(), AttendanceLog.attendance_time.desc())
        .all()
    )
    return jsonify(
        success=True,
        attendance=[_attendance_payload(log) for log in logs],
    )


@api.get("/api/classrooms")
@role_required("TEACHER")
def list_classrooms():
    classrooms = teacher_classrooms()
    return jsonify(
        success=True,
        classrooms=[
            {
                "id": classroom.id,
                "code": classroom.code,
                "name": classroom.name,
                "latitude": classroom.latitude,
                "longitude": classroom.longitude,
                "radius_meters": classroom.radius_meters,
                "is_active": classroom.is_active,
            }
            for classroom in classrooms
        ],
    )


@api.put("/api/classrooms/<int:classroom_id>")
@role_required("TEACHER")
def update_classroom(classroom_id):
    classroom = db.session.get(Classroom, classroom_id)
    if not classroom or classroom.teacher_id != current_user.teacher_id:
        raise ApiError("Classroom not found or not assigned to you.", 404, "CLASSROOM_NOT_FOUND")

    data = _payload()
    if "name" in data:
        classroom.name = _text(data["name"], "Class name")
    if "latitude" in data:
        classroom.latitude = _float_field(data["latitude"], "Latitude")
    if "longitude" in data:
        classroom.longitude = _float_field(data["longitude"], "Longitude")
    if "radius_meters" in data:
        classroom.radius_meters = _float_field(data["radius_meters"], "Radius")
    if "is_active" in data:
        classroom.is_active = bool(data["is_active"])

    geo_service.haversine(
        classroom.latitude, classroom.longitude, classroom.latitude, classroom.longitude
    )
    if classroom.radius_meters <= 0:
        raise ApiError("Radius must be greater than zero.", 400, "INVALID_FIELD")
    db.session.commit()

    return jsonify(
        success=True,
        message=f"Classroom {classroom.code} updated.",
        classroom={
            "id": classroom.id,
            "code": classroom.code,
            "name": classroom.name,
            "latitude": classroom.latitude,
            "longitude": classroom.longitude,
            "radius_meters": classroom.radius_meters,
            "is_active": classroom.is_active,
        },
    )


@api.get("/api/attendance")
@role_required("TEACHER")
def teacher_attendance():
    report_date = parse_date(request.args.get("date") or utc_now().date().isoformat())
    class_id = request.args.get("class_id")
    if class_id:
        require_teacher_classroom(class_id)

    owned_codes = [classroom.code for classroom in teacher_classrooms()]
    query = (
        db.session.query(AttendanceLog, Student)
        .filter(
            AttendanceLog.student_id == Student.id,
            AttendanceLog.attendance_date == report_date,
            AttendanceLog.class_id.in_(owned_codes) if owned_codes else False,
        )
        .order_by(AttendanceLog.attendance_time)
    )
    if class_id:
        query = query.filter(AttendanceLog.class_id == class_id)

    return jsonify(
        success=True,
        date=report_date.isoformat(),
        attendance=[
            {
                **_attendance_payload(log),
                "full_name": student.full_name,
            }
            for log, student in query.all()
        ],
    )


@api.get("/api/students")
@role_required("TEACHER")
def teacher_students():
    students = Student.query.order_by(Student.roll_number).all()
    return jsonify(
        success=True,
        students=[_student_payload(student) for student in students],
    )


@api.get("/api/export/excel")
@role_required("TEACHER")
def export_excel():
    report_date = parse_date(request.args.get("date"))
    class_id = request.args.get("class_id")
    if class_id:
        require_teacher_classroom(class_id)

    owned_codes = [classroom.code for classroom in teacher_classrooms()]
    query = db.session.query(AttendanceLog, Student).filter(
        AttendanceLog.student_id == Student.id,
        AttendanceLog.attendance_date == report_date,
        AttendanceLog.class_id.in_(owned_codes) if owned_codes else False,
    )
    if class_id:
        query = query.filter(AttendanceLog.class_id == class_id)

    rows = [
        {
            "roll_number": log.roll_number,
            "full_name": student.full_name,
            "class_id": log.class_id,
            "attendance_date": log.attendance_date.isoformat(),
            "attendance_time": log.attendance_time.strftime("%H:%M:%S"),
            "face_confidence": log.face_confidence,
            "distance_meters": log.distance_meters,
            "status": log.status,
        }
        for log, student in query.order_by(AttendanceLog.attendance_time).all()
    ]

    stream = export_service.build_attendance_workbook(rows, report_date)
    return send_file(
        stream,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"attendance_{report_date.isoformat()}.xlsx",
    )
