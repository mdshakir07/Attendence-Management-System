from datetime import time

import pytest
from sqlalchemy.exc import IntegrityError

from models import AttendanceLog, Classroom, db, utc_now


def test_exact_daily_unique_constraint_blocks_second_class(app, student):
    other_class = Classroom(
        code="CS202",
        name="Other Class",
        latitude=28.6139,
        longitude=77.2090,
        radius_meters=20.0,
        is_active=True,
    )
    db.session.add(other_class)
    db.session.flush()
    today = utc_now().date()

    db.session.add(
        AttendanceLog(
            student_id=student.id,
            roll_number=student.roll_number,
            class_id="CS101",
            attendance_date=today,
            attendance_time=time(9, 0),
            face_confidence=0.95,
            distance_meters=5.0,
            status="PRESENT",
        )
    )
    db.session.commit()

    db.session.add(
        AttendanceLog(
            student_id=student.id,
            roll_number=student.roll_number,
            class_id=other_class.code,
            attendance_date=today,
            attendance_time=time(11, 0),
            face_confidence=0.95,
            distance_meters=5.0,
            status="PRESENT",
        )
    )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()

    assert AttendanceLog.query.count() == 1
