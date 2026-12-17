
from flask import Flask


def create_app():
    app = Flask(__name__)

    from backend.app.api.v1 import health_bp

    app.register_blueprint(health_bp, url_prefix="/api/v1")

    return app
