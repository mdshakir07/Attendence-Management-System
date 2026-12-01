from functools import wraps
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, redirect, render_template, request, url_for
from flask_login import LoginManager, current_user, login_required, login_user, logout_user

from errors import ApiError
from models import User, db, utc_now
from security import limiter

login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Please log in to continue."
login_manager.login_message_category = "error"

auth = Blueprint("auth", __name__)


def init_auth(app):
    login_manager.init_app(app)


@login_manager.user_loader
def load_user(user_id):
    try:
        identifier = int(user_id)
    except (TypeError, ValueError):
        return None
    return db.session.get(User, identifier)


def wants_json():
    return request.path.startswith("/api/") or request.is_json


def safe_next(target=None):
    target = target or request.values.get("next")
    if target:
        parsed = urlsplit(target)
        if not parsed.scheme and not parsed.netloc and target.startswith("/") and not target.startswith("//"):
            return target
    return url_for("dashboards.dashboard")


@login_manager.unauthorized_handler
def unauthorized():
    if wants_json():
        return jsonify(
            {
                "success": False,
                "error_code": "AUTH_REQUIRED",
                "message": "Please log in to continue.",
            }
        ), 401
    return redirect(url_for("auth.login", next=safe_next(request.full_path.rstrip("?"))))


def role_required(*roles):
    def decorator(function):
        @wraps(function)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                message = "You do not have permission to access this resource."
                if wants_json():
                    raise ApiError(message, 403, "FORBIDDEN")
                return redirect(url_for("dashboards.dashboard"))
            return function(*args, **kwargs)

        return wrapper

    return decorator


@auth.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    if request.method == "POST":
        data = request.get_json(silent=True) if request.is_json else request.form
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        user = User.query.filter_by(email=email).first()

        if not user or not user.is_active or not user.check_password(password):
            message = "Invalid email or password."
            if request.is_json:
                return jsonify(
                    {"success": False, "error_code": "INVALID_CREDENTIALS", "message": message}
                ), 401
            return render_template(
                "login.html", error=message, email=email, next_target=data.get("next", "")
            ), 401

        login_user(user)
        user.last_login_at = utc_now()
        db.session.commit()
        target = safe_next(data.get("next"))

        if request.is_json:
            return jsonify(success=True, role=user.role, redirect=target)
        return redirect(target)

    if current_user.is_authenticated:
        return redirect(safe_next())
    return render_template("login.html", next_target=safe_next())


@auth.get("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))
