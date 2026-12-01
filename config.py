import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


def _env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    APP_ENV = os.getenv("APP_ENV", "development")
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URI", f"sqlite:///{BASE_DIR.joinpath('geoface_attend.db').as_posix()}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    TESTING = False

    CLASSROOM_LAT = float(os.getenv("CLASSROOM_LAT", "28.613900"))
    CLASSROOM_LON = float(os.getenv("CLASSROOM_LON", "77.209000"))
    ALLOWED_RADIUS_METERS = float(os.getenv("ALLOWED_RADIUS_METERS", "20"))
    MAX_GPS_ACCURACY_METERS = float(os.getenv("MAX_GPS_ACCURACY_METERS", "50"))

    FACE_DISTANCE_THRESHOLD = float(os.getenv("FACE_DISTANCE_THRESHOLD", "0.45"))
    FACE_DETECTION_CONFIDENCE = float(os.getenv("FACE_DETECTION_CONFIDENCE", "0.85"))
    MIN_SHARPNESS = float(os.getenv("MIN_SHARPNESS", "35"))
    EAR_DELTA_THRESHOLD = float(os.getenv("EAR_DELTA_THRESHOLD", "0.05"))
    EAR_CLOSED_THRESHOLD = float(os.getenv("EAR_CLOSED_THRESHOLD", "0.23"))

    QR_TTL_SECONDS = int(os.getenv("QR_TTL_SECONDS", "90"))
    DEFAULT_CLASS_ID = os.getenv("DEFAULT_CLASS_ID", "DEFAULT")
    JWT_ALGORITHM = "HS256"
    FACE_ENCRYPTION_KEY = os.getenv("FACE_ENCRYPTION_KEY", "")
    FACE_ENCRYPTION_KEY_PREVIOUS = os.getenv("FACE_ENCRYPTION_KEY_PREVIOUS", "")

    TEACHER_EMAIL = os.getenv("TEACHER_EMAIL", "teacher@geoface.local")
    TEACHER_PASSWORD = os.getenv("TEACHER_PASSWORD", "")
    TEACHER_FULL_NAME = os.getenv("TEACHER_FULL_NAME", "Demo Teacher")

    BEHIND_PROXY = _env_bool("BEHIND_PROXY")
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", BEHIND_PROXY)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PREFERRED_URL_SCHEME = "https" if BEHIND_PROXY else "http"
    RATELIMIT_ENABLED = _env_bool("RATELIMIT_ENABLED", True)
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")

    MODELS_DIR = BASE_DIR / "models"
    YUNET_MODEL_PATH = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
    SFACE_MODEL_PATH = MODELS_DIR / "face_recognition_sface_2021dec.onnx"
    FACE_LANDMARKER_PATH = MODELS_DIR / "face_landmarker.task"


class TestConfig(Config):
    APP_ENV = "testing"
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SECRET_KEY = "test-secret-only"
    BEHIND_PROXY = False
    SESSION_COOKIE_SECURE = False
    RATELIMIT_ENABLED = False
