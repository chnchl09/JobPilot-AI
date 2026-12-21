import pytest
from flask import abort

from backend.app import create_app


def test_homepage_serves_jobpilot_workspace(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"jobpilot" in response.data
    assert b"applications" in response.data
    assert b"landing-screen" in response.data
    assert b"profile-view" in response.data
    assert b"resume-view" in response.data
    assert b"ai-view" in response.data
    assert b"matching-view" in response.data
    assert b"discovery-view" in response.data
    assert b"job-details-dialog" in response.data


def test_frontend_assets_are_served(client):
    response = client.get("/static/app.js")

    assert response.status_code == 200
    assert b"/api/v1" in response.data


def test_discovery_page_wires_search_and_tracking_calls_to_backend(client):
    page = client.get("/").get_data(as_text=True)
    script = client.get("/static/app.js").get_data(as_text=True)

    assert 'href="#discover"' in page
    assert 'id="discovery-form"' in page
    assert 'id="discovery-results"' in page
    assert 'api("/discovery/providers")' in script
    assert 'api(`/discovery/search?${params}`)' in script
    assert 'api("/jobs", {' in script


def test_discovery_cards_show_required_adzuna_attribution(client):
    script = client.get("/static/app.js").get_data(as_text=True)
    styles = client.get("/static/app.css").get_data(as_text=True)

    assert 'job.provider === "Adzuna"' in script
    assert 'https://www.adzuna.in/' in script
    assert 'attribution.textContent = "Adzuna"' in script
    assert ".adzuna-attribution" in styles
    assert "min-width:116px" in styles
    assert "min-height:23px" in styles


def test_frontend_styles_are_served(client):
    response = client.get("/static/app.css")

    assert response.status_code == 200
    assert b"landing-screen" in response.data


def test_health_endpoint_returns_expected_payload(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok", "service": "jobpilot-api", "version": "v1", "database": "ok"
    }


def test_health_endpoint_returns_json_content_type(client):
    response = client.get("/api/v1/health")

    assert response.mimetype == "application/json"


@pytest.mark.parametrize("path", ["/api/v1/unknown", "/unknown"])
def test_unknown_routes_return_json_404(client, path):
    response = client.get(path)

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_health_endpoint_rejects_unsupported_methods(client, method):
    response = client.open("/api/v1/health", method=method)

    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]
    assert response.get_json()["error"]["code"] == "method_not_allowed"


def test_head_method_is_supported_by_get_route(client):
    response = client.head("/api/v1/health")

    assert response.status_code == 200
    assert response.data == b""


def test_application_factory_initializes_flask_app(app):
    assert app.name == "backend.app"
    assert app.testing is True


def test_v1_blueprint_is_registered(app):
    assert "api_v1" in app.blueprints
    assert app.blueprints["api_v1"].name == "api_v1"


def test_health_route_is_registered_at_versioned_path(app):
    route = next(
        rule for rule in app.url_map.iter_rules() if rule.rule == "/api/v1/health"
    )

    assert route.endpoint == "api_v1.health_check"
    assert route.methods == {"GET", "HEAD", "OPTIONS"}


def test_api_response_sets_security_and_no_cache_headers(client):
    response = client.get("/api/v1/health")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"


def test_request_size_limit_returns_json_error(app, client):
    app.config["MAX_CONTENT_LENGTH"] = 16
    response = client.post(
        "/api/v1/auth/register",
        data=b"{" + b" " * 20 + b"}",
        content_type="application/json",
    )

    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "request_too_large"


def test_json_limit_is_smaller_than_resume_upload_limit(client):
    response = client.post(
        "/api/v1/auth/register",
        data=b"{" + b" " * (1024 * 1024) + b"}",
        content_type="application/json",
    )

    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "request_too_large"


def test_unhandled_error_returns_generic_json(client, app):
    def raise_error():
        raise RuntimeError("private diagnostic detail")

    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.add_url_rule("/test-failure", view_func=raise_error)
    response = client.get("/test-failure")

    assert response.status_code == 500
    assert response.get_json() == {
        "error": {"code": "internal_error", "message": "Internal server error"}
    }


def test_bad_request_returns_json_error(client, app):
    def raise_bad_request():
        abort(400, description="Request parameters are invalid")

    app.add_url_rule("/test-bad-request", view_func=raise_bad_request)
    response = client.get("/test-bad-request")

    assert response.status_code == 400
    assert response.get_json() == {
        "error": {"code": "bad_request", "message": "Request parameters are invalid"}
    }
