
import os

from flask import Flask, jsonify
from dotenv import load_dotenv

from backend.app.database import init_app as init_database


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.environ.get(
            "JOBPILOT_DATABASE", os.path.join(app.instance_path, "jobpilot.sqlite3")
        ),
        MAX_CONTENT_LENGTH=1024 * 1024,
        JSON_SORT_KEYS=False,
    )
    if test_config:
        app.config.update(test_config)

    init_database(app)

    from backend.app.api.v1 import api_bp

    app.register_blueprint(api_bp, url_prefix="/api/v1")

    @app.after_request
    def set_api_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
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

    @app.errorhandler(500)
    def internal_error(_error):
        app.logger.exception("Unhandled application error")
        return jsonify(
            error={"code": "internal_error", "message": "Internal server error"}
        ), 500

    return app
