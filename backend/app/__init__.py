
import os
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request
from dotenv import load_dotenv
from werkzeug.middleware.proxy_fix import ProxyFix

from backend.app.database import init_app as init_database
from backend.app.rate_limit import limiter

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOTENV_PATH = PROJECT_ROOT / ".env"


def load_local_environment():
    """Load the repository's local environment file outside production.

    Resolving the path from this module keeps configuration independent of
    the process working directory. Existing process variables take precedence.
    """
    if os.environ.get("APP_ENV", "development").strip().lower() != "production":
        load_dotenv(dotenv_path=DOTENV_PATH, override=False)


def database_uri(instance_path):
    configured_url = os.environ.get("DATABASE_URL", "").strip()
    if configured_url:
        if configured_url.startswith(("postgres://", "postgresql://")):
            prefix = (
                "postgres://"
                if configured_url.startswith("postgres://")
                else "postgresql://"
            )
            return configured_url.replace(
                prefix, "postgresql+psycopg://", 1
            )
        return configured_url

    database_path = os.environ.get(
        "JOBPILOT_DATABASE", str(Path(instance_path) / "jobpilot.sqlite3")
    )
    return f"sqlite:///{Path(database_path).expanduser().resolve().as_posix()}"


def create_app(test_config=None):
    load_local_environment()
    app = Flask(__name__)
    app.config.from_mapping(
        APP_ENV=os.environ.get("APP_ENV", "development").lower(),
        SQLALCHEMY_DATABASE_URI=database_uri(app.instance_path),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        RATELIMIT_STORAGE_URI=os.environ.get(
            "RATELIMIT_STORAGE_URI", "memory://"
        ),
        RATELIMIT_HEADERS_ENABLED=True,
        TRUSTED_PROXY_COUNT=os.environ.get("TRUSTED_PROXY_COUNT", "0"),
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        MAX_JSON_CONTENT_LENGTH=1024 * 1024,
        RESUME_STORAGE_DIR=(
            os.environ.get("RESUME_STORAGE_DIR", "").strip()
            or str(Path(app.instance_path) / "resumes")
        ),
        JSON_SORT_KEYS=False,
    )
    if test_config:
        app.config.update(test_config)

    try:
        trusted_proxy_count = int(app.config["TRUSTED_PROXY_COUNT"])
    except ValueError as error:
        raise RuntimeError("TRUSTED_PROXY_COUNT must be an integer") from error
    if not 0 <= trusted_proxy_count <= 5:
        raise RuntimeError("TRUSTED_PROXY_COUNT must be between 0 and 5")
    if trusted_proxy_count:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=trusted_proxy_count,
            x_proto=trusted_proxy_count,
        )

    if app.config["APP_ENV"] not in {"development", "testing", "production"}:
        raise RuntimeError("APP_ENV must be development, testing, or production")

    if app.config["APP_ENV"] == "production":
        if not app.config["SQLALCHEMY_DATABASE_URI"].startswith(
            "postgresql+psycopg://"
        ):
            raise RuntimeError(
                "Production requires DATABASE_URL using PostgreSQL and psycopg"
            )
        if not app.config["RATELIMIT_STORAGE_URI"].startswith("rediss://"):
            raise RuntimeError(
                "Production requires a TLS-enabled Redis rate-limit backend"
            )
        if not os.environ.get("RESUME_STORAGE_DIR") and not (
            test_config and "RESUME_STORAGE_DIR" in test_config
        ):
            raise RuntimeError(
                "Production requires RESUME_STORAGE_DIR on persistent storage"
            )
        resume_storage = Path(app.config["RESUME_STORAGE_DIR"])
        if not resume_storage.is_absolute():
            raise RuntimeError("Production requires an absolute RESUME_STORAGE_DIR")

    from backend.app import models  # noqa: F401

    init_database(app)
    limiter.init_app(app)

    from backend.app.api.v1 import api_bp
    from backend.app.job_discovery import JobDiscoveryService
    from backend.app.job_providers import configured_job_providers

    app.extensions["job_discovery"] = JobDiscoveryService(
        configured_job_providers(os.environ)
    )
    app.register_blueprint(api_bp, url_prefix="/api/v1")

    @app.before_request
    def enforce_json_request_limit():
        if (
            request.mimetype == "application/json"
            and request.content_length is not None
            and request.content_length > app.config["MAX_JSON_CONTENT_LENGTH"]
        ):
            abort(413)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.after_request
    def set_api_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; base-uri 'self'; "
            "form-action 'self'; frame-ancestors 'none'",
        )
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.errorhandler(400)
    def bad_request(error):
        message = getattr(error, "description", "Invalid request")
        return jsonify(error={"code": "bad_request", "message": message}), 400

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify(
            error={"code": "not_found", "message": "Resource not found"}
        ), 404

    @app.errorhandler(405)
    def method_not_allowed(error):
        response = jsonify(
            error={"code": "method_not_allowed", "message": "Method not allowed"}
        )
        response.status_code = 405
        response.headers["Allow"] = error.get_response().headers["Allow"]
        return response

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify(
            error={"code": "request_too_large", "message": "Request body is too large"}
        ), 413

    @app.errorhandler(429)
    def rate_limited(error):
        response = jsonify(
            error={"code": "rate_limited", "message": "Too many requests"}
        )
        response.status_code = 429
        retry_after = error.get_response().headers.get("Retry-After")
        if retry_after:
            response.headers["Retry-After"] = retry_after
        return response

    @app.errorhandler(500)
    def internal_error(_error):
        app.logger.exception("Unhandled application error")
        return jsonify(
            error={"code": "internal_error", "message": "Internal server error"}
        ), 500

    return app
