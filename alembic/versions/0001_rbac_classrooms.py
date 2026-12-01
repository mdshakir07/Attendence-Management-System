from datetime import datetime

import sqlalchemy as sa
from alembic import op

from config import Config

revision = "0001_rbac_classrooms"
down_revision = None
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name):
    return name in _inspector().get_table_names()


def _has_column(table, name):
    return any(column["name"] == name for column in _inspector().get_columns(table))


def _has_index(table, name):
    return any(index["name"] == name for index in _inspector().get_indexes(table))


def _has_unique(table, name):
    return any(
        constraint.get("name") == name
        for constraint in _inspector().get_unique_constraints(table)
    )


def _has_foreign_key(table, name):
    return any(
        constraint.get("name") == name
        for constraint in _inspector().get_foreign_keys(table)
    )


def _has_check(table, name):
    return any(
        constraint.get("name") == name
        for constraint in _inspector().get_check_constraints(table)
    )


def _insert_classroom_if_missing(bind, code, now):
    if not code:
        return
    exists = bind.execute(
        sa.text("SELECT 1 FROM classrooms WHERE code = :code LIMIT 1"), {"code": code}
    ).first()
    if exists:
        return
    bind.execute(
        sa.text(
            "INSERT INTO classrooms "
            "(code, name, latitude, longitude, radius_meters, is_active, created_at, teacher_id) "
            "VALUES (:code, :name, :latitude, :longitude, :radius, 1, :created_at, NULL)"
        ),
        {
            "code": code,
            "name": code,
            "latitude": Config.CLASSROOM_LAT,
            "longitude": Config.CLASSROOM_LON,
            "radius": Config.ALLOWED_RADIUS_METERS,
            "created_at": now,
        },
    )


def upgrade():
    bind = op.get_bind()

    if not _has_table("teachers"):
        op.create_table(
            "teachers",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("full_name", sa.String(120), nullable=False),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
    if not _has_index("teachers", "ix_teachers_email"):
        op.create_index("ix_teachers_email", "teachers", ["email"], unique=True)

    if not _has_table("classrooms"):
        op.create_table(
            "classrooms",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("code", sa.String(64), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("teacher_id", sa.Integer(), nullable=True),
            sa.Column("latitude", sa.Float(), nullable=False),
            sa.Column("longitude", sa.Float(), nullable=False),
            sa.Column("radius_meters", sa.Float(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_classrooms_latitude"),
            sa.CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_classrooms_longitude"),
            sa.CheckConstraint("radius_meters > 0", name="ck_classrooms_radius"),
            sa.ForeignKeyConstraint(["teacher_id"], ["teachers.id"]),
        )
    if not _has_index("classrooms", "ix_classrooms_code"):
        op.create_index("ix_classrooms_code", "classrooms", ["code"], unique=True)
    if not _has_index("classrooms", "ix_classrooms_teacher_id"):
        op.create_index("ix_classrooms_teacher_id", "classrooms", ["teacher_id"])

    if not _has_table("users"):
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("role", sa.String(16), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("teacher_id", sa.Integer(), nullable=True),
            sa.Column("student_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("last_login_at", sa.DateTime(), nullable=True),
            sa.CheckConstraint("role IN ('TEACHER', 'STUDENT')", name="ck_users_role"),
            sa.ForeignKeyConstraint(["teacher_id"], ["teachers.id"]),
            sa.ForeignKeyConstraint(["student_id"], ["students.id"]),
        )
    for index_name, columns, unique in (
        ("ix_users_email", ["email"], True),
        ("ix_users_role", ["role"], False),
        ("ix_users_teacher_id", ["teacher_id"], True),
        ("ix_users_student_id", ["student_id"], True),
    ):
        if not _has_index("users", index_name):
            op.create_index(index_name, "users", columns, unique=unique)

    with op.batch_alter_table("attendance_logs") as batch_op:
        if _has_unique("attendance_logs", "uq_attendance_roll_date_class"):
            batch_op.drop_constraint("uq_attendance_roll_date_class", type_="unique")
        if not _has_unique("attendance_logs", "uq_attendance_roll_date"):
            batch_op.create_unique_constraint(
                "uq_attendance_roll_date", ["roll_number", "attendance_date"]
            )
        if not _has_column("attendance_logs", "classroom_id"):
            batch_op.add_column(sa.Column("classroom_id", sa.Integer(), nullable=True))
        if not _has_foreign_key("attendance_logs", "fk_attendance_classroom"):
            batch_op.create_foreign_key(
                "fk_attendance_classroom", "classrooms", ["classroom_id"], ["id"]
            )
        if not _has_index("attendance_logs", "ix_attendance_classroom_id"):
            batch_op.create_index("ix_attendance_classroom_id", ["classroom_id"])
        if not _has_index("attendance_logs", "ix_attendance_class_date"):
            batch_op.create_index("ix_attendance_class_date", ["class_id", "attendance_date"])
        if not _has_check("attendance_logs", "ck_attendance_status"):
            batch_op.create_check_constraint(
                "ck_attendance_status", "status IN ('PRESENT', 'ABSENT')"
            )

    now = datetime.utcnow().isoformat(sep=" ")
    _insert_classroom_if_missing(bind, Config.DEFAULT_CLASS_ID, now)
    codes = bind.execute(
        sa.text("SELECT DISTINCT class_id FROM attendance_logs WHERE class_id IS NOT NULL")
    ).fetchall()
    for row in codes:
        _insert_classroom_if_missing(bind, row[0], now)
    bind.execute(
        sa.text(
            "UPDATE attendance_logs SET classroom_id = "
            "(SELECT id FROM classrooms WHERE classrooms.code = attendance_logs.class_id) "
            "WHERE classroom_id IS NULL"
        )
    )

    classroom_column = next(
        column
        for column in _inspector().get_columns("attendance_logs")
        if column["name"] == "classroom_id"
    )
    if classroom_column["nullable"]:
        with op.batch_alter_table("attendance_logs") as batch_op:
            batch_op.alter_column("classroom_id", nullable=False)


def downgrade():
    with op.batch_alter_table("attendance_logs") as batch_op:
        if _has_unique("attendance_logs", "uq_attendance_roll_date"):
            batch_op.drop_constraint("uq_attendance_roll_date", type_="unique")
        if not _has_unique("attendance_logs", "uq_attendance_roll_date_class"):
            batch_op.create_unique_constraint(
                "uq_attendance_roll_date_class", ["roll_number", "attendance_date", "class_id"]
            )
        if _has_foreign_key("attendance_logs", "fk_attendance_classroom"):
            batch_op.drop_constraint("fk_attendance_classroom", type_="foreignkey")
        if _has_index("attendance_logs", "ix_attendance_classroom_id"):
            batch_op.drop_index("ix_attendance_classroom_id")
        if _has_index("attendance_logs", "ix_attendance_class_date"):
            batch_op.drop_index("ix_attendance_class_date")
        if _has_check("attendance_logs", "ck_attendance_status"):
            batch_op.drop_constraint("ck_attendance_status", type_="check")
        if _has_column("attendance_logs", "classroom_id"):
            batch_op.drop_column("classroom_id")

    if _has_table("users"):
        op.drop_table("users")
    if _has_table("classrooms"):
        op.drop_table("classrooms")
    if _has_table("teachers"):
        op.drop_table("teachers")
