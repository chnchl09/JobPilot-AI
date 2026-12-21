from io import BytesIO
import json
from urllib.error import HTTPError

import pytest

from backend.app.job_discovery import JobDiscoveryService
from backend.app.job_providers import (
    MAX_PROVIDER_RESPONSE_BYTES,
    JobProvider,
    JobProviderError,
    JobProviderRateLimited,
    JobProviderUnauthorized,
    JobSearchQuery,
    JoobleProvider,
    NormalizedJob,
    ProviderPage,
    configured_job_providers,
)


def job(provider="TestBoard", job_id="1", url="https://jobs.example.test/1",
        category="it", experience="mid", work_mode="remote"):
    return NormalizedJob(
        provider=provider,
        provider_job_id=job_id,
        title="Python Developer",
        company="Example Company",
        location="Bengaluru",
        summary="Build backend services.",
        url=url,
        attribution=provider,
        category=category,
        experience_level=experience,
        work_mode=work_mode,
    )


class FakeProvider(JobProvider):
    supported_filters = frozenset({"category", "experience_level", "work_mode"})

    def __init__(self, name, jobs=None, total=None, error=None):
        self.name = name
        self.jobs = jobs or []
        self.total = len(self.jobs) if total is None else total
        self.error = error
        self.received = []

    def search(self, query):
        self.received.append(query)
        if self.error:
            raise self.error
        return ProviderPage(self.jobs, self.total, query.page, query.per_page)


def test_jooble_adapter_builds_regional_post_and_normalizes_attributed_jobs():
    received = {}
    payload = {
        "totalCount": 1,
        "jobs": [
            {
                "id": 987,
                "title": "Python Developer",
                "company": "Example Company",
                "location": "Bengaluru",
                "snippet": "Python backend role",
                "source": "Employer Board",
                "type": "Full-time",
                "link": "https://in.jooble.org/jdp/987",
                "updated": "2026-12-20T12:00:00Z",
            }
        ],
    }

    def opener(request, timeout):
        received["url"] = request.full_url
        received["body"] = json.loads(request.data)
        received["timeout"] = timeout
        return BytesIO(json.dumps(payload).encode("utf-8"))

    provider = JoobleProvider("secret-key", "in", opener=opener, timeout=3)
    page = provider.search(JobSearchQuery("Python developer", "Bengaluru", 2, 10))

    assert received["url"] == "https://in.jooble.org/api/secret-key"
    assert received["body"] == {
        "keywords": "Python developer",
        "location": "Bengaluru",
        "page": "2",
        "ResultOnPage": 10,
        "companysearch": False,
    }
    assert received["timeout"] == 3
    assert page.total == 1
    assert page.jobs[0].provider == "Jooble"
    assert page.jobs[0].provider_job_id == "987"
    assert page.jobs[0].attribution == "Jooble · Employer Board"
    assert page.jobs[0].category is None
    assert page.jobs[0].experience_level is None
    assert page.jobs[0].work_mode is None


@pytest.mark.parametrize("status, error_type", [(403, JobProviderUnauthorized), (429, JobProviderRateLimited)])
def test_jooble_adapter_maps_provider_access_and_quota_errors_without_key_leak(
    status, error_type
):
    def opener(_request, timeout):
        raise HTTPError("https://in.jooble.org", status, "upstream detail", {}, BytesIO())

    provider = JoobleProvider("secret-key", "in", opener=opener)

    with pytest.raises(error_type) as error:
        provider.search(JobSearchQuery("Python developer", "Bengaluru"))
    assert "secret-key" not in str(error.value)
    assert "upstream detail" not in str(error.value)


def test_jooble_adapter_rejects_malformed_payload_and_unsafe_job_url():
    def opener(_request, timeout):
        return BytesIO(
            json.dumps(
                {
                    "jobs": [
                        {"id": 1, "title": "Unsafe", "company": "Example", "link": "http://bad.test"},
                        {"id": 2, "title": "Python Developer", "company": "Example", "link": "https://safe.test/job"},
                    ]
                }
            ).encode("utf-8")
        )

    result = JoobleProvider("key", "in", opener=opener).search(
        JobSearchQuery("Python", "India")
    )
    assert len(result.jobs) == 1
    assert result.jobs[0].url == "https://safe.test/job"

    with pytest.raises(JobProviderError, match="unsupported response"):
        JoobleProvider(
            "key", "in", opener=lambda *_args, **_kwargs: BytesIO(b"[]")
        ).search(JobSearchQuery("Python", "India"))


def test_jooble_adapter_caps_provider_response_size():
    def opener(_request, timeout):
        return BytesIO(b" " * (MAX_PROVIDER_RESPONSE_BYTES + 1))

    with pytest.raises(JobProviderError, match="oversized"):
        JoobleProvider("key", "in", opener=opener).search(
            JobSearchQuery("Python", "India")
        )


def test_provider_configuration_requires_key_and_country():
    assert configured_job_providers({}) == []
    assert configured_job_providers({"JOOBLE_API_KEY": "configured"}) == []
    assert configured_job_providers({"JOOBLE_COUNTRY": "in"}) == []
    providers = configured_job_providers(
        {"JOOBLE_API_KEY": "configured", "JOOBLE_COUNTRY": "in"}
    )
    assert len(providers) == 1
    assert providers[0].name == "Jooble"


def test_discovery_service_deduplicates_across_sources_and_reports_paging():
    first = FakeProvider("First", [job("First", "a", "https://jobs.example.test/1?utm_source=first")], total=21)
    second = FakeProvider("Second", [job("Second", "b", "https://jobs.example.test/1?utm_source=second")], total=7)
    service = JobDiscoveryService([first, second])

    result = service.search(JobSearchQuery("Python", "Bengaluru", page=1, per_page=20))

    assert len(result.items) == 1
    assert result.duplicate_count == 1
    assert result.total is None
    assert result.has_more is True
    assert result.providers == ["First", "Second"]


def test_discovery_service_filters_only_explicit_normalized_fields():
    provider = FakeProvider(
        "TestBoard",
        [job("TestBoard", "remote", work_mode="remote"), job("TestBoard", "onsite", work_mode="onsite")],
    )
    result = JobDiscoveryService([provider]).search(
        JobSearchQuery("Python", "Bengaluru", work_mode="remote")
    )

    assert [item.provider_job_id for item in result.items] == ["remote"]


def test_discovery_service_preserves_provider_error_type_for_api_mapping():
    service = JobDiscoveryService(
        [FakeProvider("Jooble", error=JobProviderUnauthorized("private"))]
    )

    with pytest.raises(JobProviderUnauthorized):
        service.search(JobSearchQuery("Python", "Bengaluru"))


def test_discovery_api_requires_authentication(client):
    response = client.get("/api/v1/discovery/providers")

    assert response.status_code == 401


def test_discovery_api_reports_unconfigured_provider_without_fake_results(
    client, auth_headers
):
    response = client.get(
        "/api/v1/discovery/search?keyword=Python&location=India",
        headers=auth_headers,
    )

    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "provider_unavailable"


def test_discovery_provider_status_does_not_expose_configured_key(
    client, auth_headers
):
    jooble = JoobleProvider("private-provider-key", "in", opener=lambda *_args: None)
    client.application.extensions["job_discovery"] = JobDiscoveryService([jooble])

    response = client.get("/api/v1/discovery/providers", headers=auth_headers)

    assert response.status_code == 200
    assert response.get_json() == {"providers": [{"name": "Jooble", "filters": []}]}
    assert "private-provider-key" not in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "query",
    [
        "location=India",
        "keyword=Python",
        "keyword=Python&location=India&page=0",
        "keyword=Python&location=India&per_page=51",
        "keyword=Python&location=India&page=abc",
        "keyword=Python&location=India&category=medical",
        "keyword=Python&location=India&experience_level=expert",
        "keyword=Python&location=India&work_mode=anywhere",
        "keyword=Python&location=India&sort=popular",
    ],
)
def test_discovery_api_rejects_invalid_search_parameters(client, auth_headers, query):
    response = client.get(f"/api/v1/discovery/search?{query}", headers=auth_headers)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"].startswith("invalid_")


def test_discovery_api_returns_normalized_page_from_an_injected_provider(
    client, auth_headers
):
    provider = FakeProvider("TestBoard", [job()], total=41)
    client.application.extensions["job_discovery"] = JobDiscoveryService([provider])

    response = client.get(
        "/api/v1/discovery/search?keyword=Python&location=Bengaluru&page=2&per_page=20",
        headers=auth_headers,
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["items"][0]["url"] == "https://jobs.example.test/1"
    assert payload["items"][0]["attribution"] == "TestBoard"
    assert payload["pagination"] == {
        "page": 2,
        "per_page": 20,
        "total": 41,
        "has_more": True,
    }
    assert provider.received[0].page == 2


def test_discovery_api_rejects_filters_jooble_cannot_verify(client, auth_headers):
    jooble = JoobleProvider("key", "in", opener=lambda *_args: None)
    client.application.extensions["job_discovery"] = JobDiscoveryService([jooble])

    response = client.get(
        "/api/v1/discovery/search?keyword=Python&location=India&work_mode=remote",
        headers=auth_headers,
    )

    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "unsupported_filter"


@pytest.mark.parametrize(
    ("provider_error", "status", "code"),
    [
        (JobProviderUnauthorized("must not leak"), 502, "provider_authentication_failed"),
        (JobProviderRateLimited("must not leak"), 503, "provider_rate_limited"),
        (JobProviderError("must not leak"), 502, "provider_error"),
    ],
)
def test_discovery_api_maps_provider_failures_without_upstream_details(
    client, auth_headers, provider_error, status, code
):
    provider = FakeProvider("TestBoard", error=provider_error)
    client.application.extensions["job_discovery"] = JobDiscoveryService([provider])

    response = client.get(
        "/api/v1/discovery/search?keyword=Python&location=India",
        headers=auth_headers,
    )

    assert response.status_code == status
    assert response.get_json()["error"]["code"] == code
    assert "must not leak" not in response.get_data(as_text=True)
