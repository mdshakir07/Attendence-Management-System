from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADERS = [
    "Roll Number",
    "Full Name",
    "Class",
    "Date",
    "Time",
    "Face Confidence",
    "Distance (m)",
    "Status",
]


def _row_values(row):
    if isinstance(row, dict):
        return [row.get(key) for key in (
            "roll_number", "full_name", "class_id", "attendance_date",
            "attendance_time", "face_confidence", "distance_meters", "status",
        )]
    return [
        row.roll_number,
        row.student.full_name,
        row.class_id,
        row.attendance_date.isoformat(),
        row.attendance_time.strftime("%H:%M:%S"),
        row.face_confidence,
        row.distance_meters,
        row.status,
    ]


def build_attendance_workbook(rows, report_date):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Attendance"
    sheet.append(HEADERS)

    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in rows:
        sheet.append(_row_values(row))

    for index in range(1, len(HEADERS) + 1):
        sheet.column_dimensions[get_column_letter(index)].width = 18

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{max(sheet.max_row, 1)}"

    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream
