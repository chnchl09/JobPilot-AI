def create_job(client, auth_headers, **overrides):
    payload = {
        "company": "Acme AI",
        "title": "Backend Engineer",
        "location": "Remote",
        "url": "https://jobs.example.com/123",
        "status": "saved",
        "notes": "Follow up next week",
        "applied_on": None,
    }
    payload.update(overrides)
    return client.post("/api/v1/jobs", json=payload, headers=auth_headers)


def test_create_and_get_job_application(client, auth_headers):
    created = create_job(client, auth_headers)
    job = created.get_json()["job"]
    fetched = client.get(f"/api/v1/jobs/{job['id']}", headers=auth_headers)

    assert created.status_code == 201
    assert job["company"] == "Acme AI"
    assert job["status"] == "saved"
    assert fetched.status_code == 200
    assert fetched.get_json()["job"]["id"] == job["id"]


def test_list_jobs_filters_by_status_and_paginates(client, auth_headers):
    create_job(client, auth_headers, status="saved")
    create_job(client, auth_headers, status="applied", applied_on="2026-08-01")

    response = client.get(
        "/api/v1/jobs?status=applied&limit=1&offset=0", headers=auth_headers
    )
    payload = response.get_json()

    assert response.status_code == 200
    assert len(payload["items"]) == 1
    assert payload["items"][0]["status"] == "applied"
    assert payload["pagination"] == {"limit": 1, "offset": 0, "total": 1}


def test_update_job_changes_allowed_fields(client, auth_headers):
    job = create_job(client, auth_headers).get_json()["job"]
    response = client.patch(
        f"/api/v1/jobs/{job['id']}",
        json={"status": "interviewing", "notes": "Interview scheduled"},
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.get_json()["job"]["status"] == "interviewing"
    assert response.get_json()["job"]["notes"] == "Interview scheduled"


def test_delete_job_application(client, auth_headers):
    job = create_job(client, auth_headers).get_json()["job"]
    deleted = client.delete(f"/api/v1/jobs/{job['id']}", headers=auth_headers)
    fetched = client.get(f"/api/v1/jobs/{job['id']}", headers=auth_headers)

    assert deleted.status_code == 204
    assert fetched.status_code == 404


def test_user_cannot_access_another_users_job(client, auth_headers):
    job = create_job(client, auth_headers).get_json()["job"]
    second_user = client.post(
        "/api/v1/auth/register",
        json={"email": "second@example.com", "password": "another-secure-password"},
    ).get_json()
    other_headers = {"Authorization": f"Bearer {second_user['token']}"}

    response = client.get(f"/api/v1/jobs/{job['id']}", headers=other_headers)

    assert response.status_code == 404


def test_create_job_rejects_invalid_status_and_url(client, auth_headers):
    response = create_job(
        client,
        auth_headers,
        status="hired-ish",
        url="javascript:alert(1)",
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_job"


def test_update_rejects_unknown_fields_and_empty_payload(client, auth_headers):
    job = create_job(client, auth_headers).get_json()["job"]
    unknown = client.patch(
        f"/api/v1/jobs/{job['id']}", json={"user_id": "other"}, headers=auth_headers
    )
    empty = client.patch(f"/api/v1/jobs/{job['id']}", json={}, headers=auth_headers)

    assert unknown.status_code == 400
    assert unknown.get_json()["error"]["code"] == "unknown_fields"
    assert empty.status_code == 400
    assert empty.get_json()["error"]["code"] == "empty_update"


def test_list_rejects_invalid_pagination(client, auth_headers):
    response = client.get("/api/v1/jobs?limit=1000", headers=auth_headers)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_pagination"


def test_list_rejects_invalid_status(client, auth_headers):
    response = client.get("/api/v1/jobs?status=unknown", headers=auth_headers)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_status"


def test_create_job_requires_company_and_title(client, auth_headers):
    response = client.post("/api/v1/jobs", json={}, headers=auth_headers)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_job"


def test_create_job_rejects_invalid_date(client, auth_headers):
    response = create_job(client, auth_headers, applied_on="2026-02-30")

    assert response.status_code == 400
    assert "applied_on" in response.get_json()["error"]["message"]


def test_create_job_rejects_url_above_storage_limit(client, auth_headers):
    response = create_job(client, auth_headers, url="https://example.com/" + "x" * 2050)

    assert response.status_code == 400
    assert "url" in response.get_json()["error"]["message"]


def test_update_nonexistent_job_returns_not_found(client, auth_headers):
    response = client.patch(
        "/api/v1/jobs/does-not-exist", json={"status": "applied"}, headers=auth_headers
    )

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"
