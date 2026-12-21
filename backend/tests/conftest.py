import pytest

from backend.app import create_app
from backend.app.database import db


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Create an isolated Flask application for each test."""
    monkeypatch.setenv("ADZUNA_LISTINGS_ENABLED", "false")
    database_path = (tmp_path / "jobpilot-test.sqlite3").as_posix()
    application = create_app(
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_path}",
            "RESUME_STORAGE_DIR": (tmp_path / "resume-files").as_posix(),
        }
    )
    application.config["TESTING"] = True
    with application.app_context():
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def client(app):
    """Provide a test client bound to the test's application."""
    return app.test_client()


@pytest.fixture
def account(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "person@example.com", "password": "a-secure-test-password"},
    )
    assert response.status_code == 201
    return response.get_json()


@pytest.fixture
def auth_headers(account):
    return {"Authorization": f"Bearer {account['token']}"}
