from backend.app.matching import match_profile_to_description
from backend.app.models import CandidateProfile


def test_matching_reports_explicit_matched_and_missing_profile_signals(app):
    profile = CandidateProfile(
        user_id="user-1",
        skills=["Python", "Flask"],
        teaching_subjects=["Computer Science"],
        target_roles=["Python engineer"],
        first_name="",
        last_name="",
        headline="",
        role_track="both",
        location="",
        work_mode="any",
        years_experience=0,
        preferred_locations=[],
        bio="",
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )

    result = match_profile_to_description(
        profile, "Seeking a Python engineer with Computer Science knowledge."
    )

    assert result["score"] == 75
    assert result["matched_signals"] == [
        {"category": "skill", "signal": "Python"},
        {"category": "teaching subject", "signal": "Computer Science"},
        {"category": "target role", "signal": "Python engineer"},
    ]
    assert result["not_found_signals"] == [{"category": "skill", "signal": "Flask"}]
    assert result["method"].startswith("exact profile phrase coverage")


def test_matching_does_not_count_substrings_inside_other_words(app):
    profile = CandidateProfile(
        user_id="user-1", skills=["Go"], teaching_subjects=[], target_roles=[],
        first_name="", last_name="", headline="", role_track="it", location="",
        work_mode="any", years_experience=0, preferred_locations=[], bio="",
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )

    result = match_profile_to_description(profile, "Google Cloud engineer")

    assert result["score"] == 0


def test_match_api_returns_explainable_score(client, auth_headers):
    client.put(
        "/api/v1/profile",
        json={"skills": ["Python", "PostgreSQL"], "target_roles": ["Backend engineer"]},
        headers=auth_headers,
    )
    response = client.post(
        "/api/v1/matches/score",
        json={"job_description": "Backend engineer. Python is required."},
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.get_json()["match"]["score"] == 67
    assert response.get_json()["match"]["matched_count"] == 2
    assert response.get_json()["match"]["not_found_signals"] == [
        {"category": "skill", "signal": "PostgreSQL"}
    ]


def test_match_api_requires_profile_evidence(client, auth_headers):
    response = client.post(
        "/api/v1/matches/score",
        json={"job_description": "Backend engineer"},
        headers=auth_headers,
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "profile_required"


def test_match_api_requires_valid_json_and_description(client, auth_headers):
    missing = client.post("/api/v1/matches/score", json={}, headers=auth_headers)
    extra = client.post(
        "/api/v1/matches/score",
        json={"job_description": "Engineer", "score": 100},
        headers=auth_headers,
    )

    assert missing.status_code == 400
    assert extra.get_json()["error"]["code"] == "invalid_fields"
