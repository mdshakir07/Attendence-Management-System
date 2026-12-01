# GeoFace Attend

Zero-hardware classroom attendance system with role-based teacher and student dashboards. Proxy check-ins are blocked by three factors: a short-lived signed QR token, a liveness-checked face match, and per-classroom Haversine GPS geofencing.

## 30-second interview pitch

> I built GeoFace Attend, a Python attendance system with separate teacher and student dashboards. Teachers own classrooms, configure geofences, project a 90-second signed QR, and export Excel reports. Students register with a selfie and password, then check in with a blink-verified face match and GPS. The database enforces one check-in per roll number per day and stores embeddings encrypted.

## Roles

| Role | Dashboard | Can do | Cannot do |
|---|---|---|---|
| Teacher | `/teacher/dashboard` | Manage classrooms/geofences, open live QR, generate tokens, view attendance, export Excel | Check in as a student, view student-only APIs |
| Student | `/student/dashboard` | View profile/history/today's status, open QR check-in page and submit attendance | Generate QR tokens, export reports, view other students |
| Guest | `/login` | Register as a student, claim a migrated account, sign in | Access either dashboard |

Role checks are enforced server-side with Flask-Login plus `@role_required`; tabs in the shared base template are only rendered for the signed-in role.

## Stack

- Flask + Flask-SQLAlchemy + Flask-Login + Flask-Limiter (SQLite by default, PostgreSQL URI configurable)
- Alembic migrations; `psycopg2-binary` included for PostgreSQL
- PyJWT for 90-second HMAC-signed QR tokens
- OpenCV SFace + YuNet + MediaPipe FaceMesh for embeddings, detection, and EAR blink liveness
- `cryptography` Fernet for encrypted embeddings, with `enc:v2` format and previous-key fallback
- openpyxl for in-memory `.xlsx` reports
- Vanilla JS with `getUserMedia` and `geolocation`
- pytest, Ruff, and mypy for verification

`face_recognition`/dlib is not used because there is no dependable dlib wheel for Python 3.13 on Windows. SFace + MediaPipe provides the same capability set.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with a strong `SECRET_KEY`, classroom coordinates, radius, and teacher credentials. Generate stable encryption and JWT secrets:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

For an existing database, run the migration before starting the app:

```powershell
alembic upgrade head
python seed_admin.py
python seed_demo.py
python app.py
```

For a fresh database, `create_app()` creates the current schema automatically, but running `alembic upgrade head` is still recommended so the version is stamped.

`seed_admin.py` creates the first teacher from `TEACHER_EMAIL`, `TEACHER_PASSWORD`, and `TEACHER_FULL_NAME`, plus the default classroom. It refuses weak/default passwords. You can override with `python seed_admin.py --email you@school.edu --password ... --name ...`.

`seed_demo.py` creates three student accounts (`2024CS001@student.local`, etc.) with `DEMO_STUDENT_PASSWORD`, sample attendance, and a default classroom. Pass `--faces ROLL=path\to\selfie.jpg` to use a real selfie instead of a placeholder embedding.

## Demo walkthrough

1. Open `/login` and sign in as the seeded teacher.
2. Open `/teacher/dashboard`. Review classes, set geofence radius/coordinates, and click **Open live QR**.
3. Project `/instructor/qr?class_id=...`. It auto-refreshes every 90 seconds.
4. On a phone, sign in as a student, scan the live QR, capture the blink burst, refresh location, and submit.
5. The student dashboard shows today's status and history; the teacher dashboard shows the live count and table.
6. Download `/api/export/excel?date=YYYY-MM-DD&class_id=...` from the teacher dashboard.

For mobile camera/GPS, HTTPS is required. Behind a tunnel, set `BEHIND_PROXY=true` and `SESSION_COOKIE_SECURE=true`:

```powershell
cloudflared tunnel --url http://localhost:5000
```

## API

| Method | Endpoint | Role | Purpose |
|---|---|---|---|
| GET/POST | `/login` | Guest | Role-based sign-in |
| GET | `/teacher/dashboard` | Teacher | Class controls, geofence form, attendance table |
| GET | `/student/dashboard` | Student | Own status and history |
| POST | `/api/register` | Guest | Enroll student with selfie, consent, email, password |
| POST | `/api/student/claim` | Guest | Face-verified account creation for migrated students |
| GET | `/instructor/qr` | Teacher | Auto-refreshing live QR page |
| GET | `/api/qr-token` | Teacher | Fresh signed token, URL, classroom id, TTL |
| GET | `/attend?token=...` | Student | Mobile check-in UI |
| POST | `/api/attend` | Student | Token → GPS accuracy → liveness → face → geofence → insert |
| GET | `/api/classrooms` | Teacher | List owned classrooms |
| PUT | `/api/classrooms/<id>` | Teacher | Update per-classroom geofence |
| GET | `/api/attendance` | Teacher | JSON attendance for a date/class |
| GET | `/api/students` | Teacher | Registered students |
| GET | `/api/student/me` | Student | Profile and today's status |
| GET | `/api/student/attendance` | Student | Own check-in history |
| GET | `/api/export/excel?date=...` | Teacher | Formatted `.xlsx` download |

Every error returns `{ "success": false, "error_code": "...", "message": "..." }`, including `FORBIDDEN` for role violations.

## Engineering decisions

- **Database constraints over application checks:** `UNIQUE(roll_number, attendance_date)` blocks duplicate check-ins even across classes and concurrent double-submits.
- **Short-lived tokens:** 90-second HMAC-signed JWT with `classroom_id`, `jti`, and UTC session date. Expired tokens require rescanning the projector QR; the student UI never self-refreshes a token.
- **Lightweight liveness:** EAR blink detection across a 3-frame burst with a sharpness heuristic, avoiding heavy 3D models.
- **Cheap checks first:** Token, role, GPS accuracy, and liveness run before face embedding comparison.
- **Encryption at rest:** Embeddings are Fernet-encrypted; `enc:v1` rows remain readable and can be re-encrypted to `enc:v2`.
- **Rate limiting and secure cookies:** Login, check-in, and QR endpoints are limited; secure cookies and proxy headers are enabled behind HTTPS tunnels.

## Limitations and next steps

- Indoor GPS can drift 10–20m; add Wi-Fi BSSID or Bluetooth beacons for production-grade proximity.
- The liveness check resists casual photo/screen replay, not sophisticated deepfakes.
- Use PostgreSQL, a persistent `FACE_ENCRYPTION_KEY`, `APP_ENV=production`, and Redis-backed `RATELIMIT_STORAGE_URI` in production.
- Add an approval workflow if you need more than seeded/instructor-created teacher accounts.

## Verification

```powershell
python -m pytest -q
python -m ruff check .
python -m mypy .
python -m pip check
alembic upgrade head
```

Tests cover roles/dashboards, exact daily uniqueness, per-classroom geofence boundaries, account claim, token expiry/tampering, face and image errors, duplicate check-in, GPS accuracy, encryption, and valid `.xlsx` export.

## Layout

```text
app.py, config.py, models.py, routes.py, auth.py, dashboards.py, helpers.py, security.py
seed_admin.py, seed_demo.py, errors.py
alembic/           migration scaffolding and RBAC/classroom migration
services/          face, geo, token, export, crypto helpers
templates/         base, login, register, claim, attend, instructor_qr, dashboards/
static/            style.css, capture.js
models/            ONNX and MediaPipe model assets
tests/             geo, face, API, auth, dashboard, token, claim, DB constraints
```
