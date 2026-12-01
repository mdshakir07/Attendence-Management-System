from flask import Flask, g, jsonify
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from auth import auth, init_auth
from config import Config
from errors import ApiError
from models import db
from security import init_rate_limit

WEAK_SECRETS = {
    "",
    "dev-only-change-me",
    "replace-with-a-long-random-secret",
    "test-secret-only",
}


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)
    _validate_security_config(app)

    if app.config.get("BEHIND_PROXY"):
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1
        )

    db.init_app(app)
    init_auth(app)
    init_rate_limit(app)

    from dashboards import dashboards
    from routes import api

    app.register_blueprint(auth)
    app.register_blueprint(dashboards)
    app.register_blueprint(api)
    _register_error_handlers(app)

    @app.before_request
    def clear_login_cache():
        g.pop("_login_user", None)

    with app.app_context():
        db.create_all()

    return app


def _validate_security_config(app):
    if app.config.get("APP_ENV") == "production" and app.config.get("SECRET_KEY") in WEAK_SECRETS:
        raise RuntimeError(
            "SECRET_KEY must be set to a strong random value when APP_ENV=production."
        )


def _register_error_handlers(app):
    @app.errorhandler(ApiError)
    def handle_api_error(error):
        return jsonify(error.to_dict()), error.status_code

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        return jsonify(
            {
                "success": False,
                "error_code": "HTTP_ERROR",
                "message": error.description,
            }
        ), error.code

    @app.errorhandler(SQLAlchemyError)
    def handle_database_error(error):
        app.logger.exception("Database error: %s", error)
        return jsonify(
            {
                "success": False,
                "error_code": "DATABASE_ERROR",
                "message": "A database error occurred. Please try again.",
            }
        ), 500

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        app.logger.exception("Unexpected error: %s", error)
        return jsonify(
            {
                "success": False,
                "error_code": "INTERNAL_ERROR",
                "message": "Something went wrong. Please try again.",
            }
        ), 500


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5000, debug=True)
