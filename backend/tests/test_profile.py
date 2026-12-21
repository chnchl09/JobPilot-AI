def test_profile_requires_authentication(client):
    response = client.get("/api/v1/profile")

    assert response.status_code == 401


def test_get_profile_returns_empty_defaults_without_writing(client, auth_headers):
    response = client.get("/api/v1/profile", headers=auth_headers)
    profile = response.get_json()["profile"]

    assert response.status_code == 200
    assert profile["role_track"] == "it"
    assert profile["work_mode"] == "any"
    assert profile["skills"] == []
    assert profile["created_at"] is None


def test_save_and_read_candidate_profile(client, auth_headers):
    payload = {
        "first_name": "Ada",
        "last_name": "Lovelace",
        "headline": "Backend engineer",
        "role_track": "both",
        "target_roles": ["Python developer", "AI engineer"],
        "location": "London",
        "work_mode": "remote",
        "years_experience": 8,
        "skills": ["Python", "Flask", "Python"],
        "teaching_subjects": ["Computer Science"],
        "preferred_locations": ["London", "Remote"],
        "bio": "Backend and AI systems engineer.",
    }
    saved = client.put("/api/v1/profile", json=payload, headers=auth_headers)
    fetched = client.get("/api/v1/profile", headers=auth_headers)

    assert saved.status_code == 200
    assert saved.get_json()["profile"]["skills"] == ["Python", "Flask"]
    assert fetched.get_json()["profile"]["headline"] == "Backend engineer"
    assert fetched.get_json()["profile"]["updated_at"] is not None


def test_profile_updates_are_partial(client, auth_headers):
    client.put(
        "/api/v1/profile", json={"first_name": "Ada", "skills": ["Python"]},
        headers=auth_headers,
    )
    response = client.put(
        "/api/v1/profile", json={"headline": "Senior engineer"},
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.get_json()["profile"]["first_name"] == "Ada"
    assert response.get_json()["profile"]["skills"] == ["Python"]
    assert response.get_json()["profile"]["headline"] == "Senior engineer"


def test_profiles_are_isolated_between_accounts(client, auth_headers):
    client.put(
        "/api/v1/profile", json={"first_name": "Ada"}, headers=auth_headers
    )
    other = client.post(
        "/api/v1/auth/register",
        json={
            "email": "profile-other@example.com",
            "password": "another-secure-password",
        },
    ).get_json()
    other_headers = {"Authorization": f"Bearer {other['token']}"}

    response = client.get("/api/v1/profile", headers=other_headers)

    assert response.status_code == 200
    assert response.get_json()["profile"]["first_name"] == ""


def test_profile_rejects_invalid_fields_and_values(client, auth_headers):
    response = client.put(
        "/api/v1/profile",
        json={"role_track": "astronaut", "years_experience": True, "admin": True},
        headers=auth_headers,
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_profile"


def test_profile_rejects_non_object_json(client, auth_headers):
    response = client.put(
        "/api/v1/profile", json=["not", "an", "object"], headers=auth_headers
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_json"
