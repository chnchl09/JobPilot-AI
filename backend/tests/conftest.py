import pytest

from backend.app import create_app


@pytest.fixture
def app(tmp_path):
    """Create an isolated Flask application for each test."""
    application = create_app({"DATABASE": str(tmp_path / "jobpilot-test.sqlite3")})
    application.config["TESTING"] = True
    return application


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
