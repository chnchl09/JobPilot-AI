
from backend.app import create_app


def test_health_endpoint():
    app = create_app()
    client = app.test_client()

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json["status"] == "ok"
    assert response.json["service"] == "jobpilot-api"
    assert response.json["version"] == "v1"


def test_health_endpoint_returns_json():
    app = create_app()
    client = app.test_client()

    response = client.get("/api/v1/health")

    assert response.content_type == "application/json"


def test_unknown_endpoint_returns_404():
    app = create_app()
    client = app.test_client()

    response = client.get("/api/v1/unknown")

    assert response.status_code == 404
