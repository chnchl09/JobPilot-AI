import hashlib

from backend.app.database import db
from backend.app.models import AccessToken, User


def test_registration_returns_user_and_bearer_token(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "  PERSON@example.com ", "password": "a-secure-test-password"},
    )

    assert response.status_code == 201
    payload = response.get_json()
    assert payload["user"]["email"] == "person@example.com"
    assert payload["token"]
    assert payload["expires_at"]


def test_registration_stores_only_hashed_password_and_token(client, app):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "person@example.com", "password": "a-secure-test-password"},
    )
    token = response.get_json()["token"]

    with app.app_context():
        user = db.session.query(User).one()
        access_token = db.session.query(AccessToken).one()
        assert user.password_hash != "a-secure-test-password"
        assert access_token.token_hash != token


def test_registration_rejects_invalid_input(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "short"},
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_email"


def test_registration_rejects_duplicate_email_case_insensitively(client, account):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "PERSON@example.com", "password": "another-secure-password"},
    )

    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "email_in_use"


def test_login_returns_token_for_valid_credentials(client, account):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "person@example.com", "password": "a-secure-test-password"},
    )

    assert response.status_code == 200
    assert response.get_json()["user"]["id"] == account["user"]["id"]
    assert response.get_json()["token"] != account["token"]


def test_login_does_not_disclose_which_credential_is_wrong(client, account):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "person@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_credentials"


def test_protected_route_requires_authentication(client):
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "authentication_required"


def test_current_user_returns_authenticated_account(client, account, auth_headers):
    response = client.get("/api/v1/auth/me", headers=auth_headers)

    assert response.status_code == 200
    assert response.get_json()["user"]["id"] == account["user"]["id"]


def test_logout_revokes_bearer_token(client, auth_headers):
    response = client.post("/api/v1/auth/logout", headers=auth_headers)
    follow_up = client.get("/api/v1/auth/me", headers=auth_headers)

    assert response.status_code == 204
    assert follow_up.status_code == 401


def test_bearer_token_with_invalid_scheme_is_rejected(client):
    response = client.get("/api/v1/auth/me", headers={"Authorization": "Basic abc"})

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "authentication_required"


def test_expired_bearer_token_is_rejected(client, app, account, auth_headers):
    token_hash = hashlib.sha256(account["token"].encode("utf-8")).hexdigest()
    with app.app_context():
        token = db.session.get(AccessToken, token_hash)
        token.expires_at = "2000-01-01T00:00:00+00:00"
        db.session.commit()

    response = client.get("/api/v1/auth/me", headers=auth_headers)

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_login_is_rate_limited(client):
    for _ in range(5):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "unknown@example.com", "password": "wrong-password"},
        )
        assert response.status_code == 401

    limited_response = client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.com", "password": "wrong-password"},
    )

    assert limited_response.status_code == 429
    assert limited_response.get_json()["error"]["code"] == "rate_limited"
    assert int(limited_response.headers["Retry-After"]) > 0
