from io import BytesIO
import json
from urllib.error import HTTPError

import pytest

from backend.app.job_discovery import JobDiscoveryService
from backend.app.job_providers import (
    AdzunaProvider,
    MAX_PROVIDER_RESPONSE_BYTES,
    JobProvider,
    JobProviderError,
    JobProviderRateLimited,
    JobProviderUnauthorized,
    JobSearchQuery,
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


def test_provider_configuration_uses_only_licensed_adzuna_setup():
    assert configured_job_providers({}) == []
    assert configured_job_providers(
        {"JOOBLE_API_KEY": "ignored-dummy", "JOOBLE_COUNTRY": "in"}
    ) == []
    credentials = {"ADZUNA_APP_ID": "dummy-id", "ADZUNA_APP_KEY": "dummy-key"}
    assert configured_job_providers(credentials) == []
    assert configured_job_providers(
        {**credentials, "ADZUNA_LISTINGS_ENABLED": "true"}
    )[0].name == "Adzuna"
    assert configured_job_providers(
        {
            **credentials,
            "ADZUNA_LISTINGS_ENABLED": "true",
            "JOOBLE_API_KEY": "ignored-dummy-value",
            "JOOBLE_COUNTRY": "in",
        }
    )[0].name == "Adzuna"


def test_adzuna_provider_is_missing_without_both_credentials():
    assert configured_job_providers(
        {"ADZUNA_APP_ID": "dummy-id", "ADZUNA_LISTINGS_ENABLED": "true"}
    ) == []
    assert configured_job_providers(
        {"ADZUNA_APP_KEY": "dummy-key", "ADZUNA_LISTINGS_ENABLED": "true"}
    ) == []


def test_adzuna_adapter_builds_india_get_and_normalizes_results():
    received = {}
    payload = {
        "count": 19,
        "results": [
            {
                "id": "adzuna-123",
                "title": "Python Developer",
                "company": {"display_name": "Example Systems"},
                "location": {"display_name": "Bengaluru, Karnataka"},
                "description": "Build and maintain Python services.",
                "redirect_url": "http://adzuna.in/jobs/land/ad/adzuna-123",
                "salary_min": 900000,
                "salary_max": 1200000,
                "salary_is_predicted": 1,
                "contract_time": "full_time",
                "contract_type": "permanent",
                "created": "2026-12-20T12:00:00Z",
            }
        ],
    }

    def opener(request, timeout):
        from urllib.parse import parse_qs, urlsplit

        received["url"] = urlsplit(request.full_url)
        received["params"] = parse_qs(received["url"].query)
        received["method"] = request.get_method()
        received["timeout"] = timeout
        return BytesIO(json.dumps(payload).encode("utf-8"))

    provider = AdzunaProvider(
        "dummy-app-id", "dummy-app-key", opener=opener, timeout=3
    )
    page = provider.search(
        JobSearchQuery("Python developer", "Bengaluru", page=2, per_page=5)
    )

    assert received["url"].netloc == "api.adzuna.com"
    assert received["url"].path == "/v1/api/jobs/in/search/2"
    assert received["params"] == {
        "app_id": ["dummy-app-id"],
        "app_key": ["dummy-app-key"],
        "results_per_page": ["5"],
        "what": ["Python developer"],
        "where": ["Bengaluru"],
        "content-type": ["application/json"],
    }
    assert received["method"] == "GET"
    assert received["timeout"] == 3
    assert page.total == 19
    assert page.page == 2
    assert page.per_page == 5
    result = page.jobs[0]
    assert result.provider == "Adzuna"
    assert result.provider_job_id == "adzuna-123"
    assert result.title == "Python Developer"
    assert result.company == "Example Systems"
    assert result.location == "Bengaluru, Karnataka"
    assert result.summary == "Build and maintain Python services."
    assert result.url == "http://adzuna.in/jobs/land/ad/adzuna-123"
    assert result.salary == "900000–1200000 (estimated by Adzuna)"
    assert result.employment_type == "full_time · permanent"
    assert result.updated_at == "2026-12-20T12:00:00Z"
    assert result.attribution == "Adzuna"


def test_adzuna_adapter_handles_missing_optional_fields_and_unsafe_urls():
    payload = {
        "count": 2,
        "results": [
            {
                "id": "without-optionals",
                "title": "Teaching Assistant",
                "redirect_url": "https://www.adzuna.in/jobs/land/ad/one",
            },
            {"id": "unsafe", "title": "Unsafe", "redirect_url": "javascript:alert(1)"},
        ],
    }
    provider = AdzunaProvider(
        "dummy-app-id",
        "dummy-app-key",
        opener=lambda *_args, **_kwargs: BytesIO(json.dumps(payload).encode("utf-8")),
    )

    page = provider.search(JobSearchQuery("Teacher", "India"))

    assert len(page.jobs) == 1
    result = page.jobs[0]
    assert result.company == ""
    assert result.location == ""
    assert result.summary == ""
    assert result.salary is None
    assert result.employment_type is None
    assert result.updated_at is None
    assert result.attribution == "Adzuna"


@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (401, JobProviderUnauthorized),
        (403, JobProviderUnauthorized),
        (429, JobProviderRateLimited),
        (500, JobProviderError),
    ],
)
def test_adzuna_adapter_maps_http_errors_without_credential_leaks(status, error_type):
    def opener(_request, timeout):
        raise HTTPError(
            "https://api.adzuna.com/private-query", status, "private upstream body",
            {}, BytesIO(),
        )

    provider = AdzunaProvider("dummy-app-id", "dummy-app-key", opener=opener)

    with pytest.raises(error_type) as error:
        provider.search(JobSearchQuery("Python", "India"))

    assert "dummy-app-key" not in str(error.value)
    assert "private upstream body" not in str(error.value)


def test_adzuna_adapter_maps_timeout_and_rejects_bad_payloads():
    provider = AdzunaProvider(
        "dummy-app-id",
        "dummy-app-key",
        opener=lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError()),
    )
    with pytest.raises(JobProviderError, match="temporarily unavailable"):
        provider.search(JobSearchQuery("Python", "India"))

    provider = AdzunaProvider(
        "dummy-app-id",
        "dummy-app-key",
        opener=lambda *_args, **_kwargs: BytesIO(b"[]"),
    )
    with pytest.raises(JobProviderError, match="unsupported response"):
        provider.search(JobSearchQuery("Python", "India"))


def test_adzuna_adapter_enforces_response_size_limit():
    provider = AdzunaProvider(
        "dummy-app-id",
        "dummy-app-key",
        opener=lambda *_args, **_kwargs: BytesIO(
            b" " * (MAX_PROVIDER_RESPONSE_BYTES + 1)
        ),
    )
    with pytest.raises(JobProviderError, match="oversized"):
        provider.search(JobSearchQuery("Python", "India"))


def test_adzuna_duplicate_results_are_removed_by_provider_neutral_service():
    result = {
        "id": "same-id",
        "title": "Python Developer",
        "redirect_url": "https://www.adzuna.in/jobs/land/ad/same-id",
    }
    provider = AdzunaProvider(
        "dummy-app-id",
        "dummy-app-key",
        opener=lambda *_args, **_kwargs: BytesIO(
            json.dumps({"count": 2, "results": [result, result]}).encode("utf-8")
        ),
    )

    page = provider.search(JobSearchQuery("Python", "Bengaluru"))
    discovery = JobDiscoveryService([FakeProvider("Adzuna", page.jobs, total=2)])
    deduplicated = discovery.search(JobSearchQuery("Python", "Bengaluru"))

    assert len(deduplicated.items) == 1
    assert deduplicated.duplicate_count == 1


def test_discovery_service_deduplicates_across_sources_and_reports_paging():
    first = FakeProvider(
        "First",
        [job("First", "a", "https://jobs.example.test/1?utm_source=first")],
        total=21,
    )
    second = FakeProvider(
        "Second",
        [job("Second", "b", "https://jobs.example.test/1?utm_source=second")],
        total=7,
    )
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
        [
            job("TestBoard", "remote", work_mode="remote"),
            job("TestBoard", "onsite", work_mode="onsite"),
        ],
    )
    result = JobDiscoveryService([provider]).search(
        JobSearchQuery("Python", "Bengaluru", work_mode="remote")
    )

    assert [item.provider_job_id for item in result.items] == ["remote"]


def test_discovery_service_preserves_provider_error_type_for_api_mapping():
    service = JobDiscoveryService(
        [FakeProvider("Adzuna", error=JobProviderUnauthorized("private"))]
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
    adzuna = AdzunaProvider(
        "dummy-app-id", "dummy-app-key", opener=lambda *_args: None
    )
    client.application.extensions["job_discovery"] = JobDiscoveryService([adzuna])

    response = client.get("/api/v1/discovery/providers", headers=auth_headers)

    assert response.status_code == 200
    assert response.get_json() == {"providers": [{"name": "Adzuna", "filters": []}]}
    assert "dummy-app-id" not in response.get_data(as_text=True)
    assert "dummy-app-key" not in response.get_data(as_text=True)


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


def test_discovery_api_rejects_filters_adzuna_cannot_verify(client, auth_headers):
    adzuna = AdzunaProvider(
        "dummy-app-id", "dummy-app-key", opener=lambda *_args: None
    )
    client.application.extensions["job_discovery"] = JobDiscoveryService([adzuna])

    response = client.get(
        "/api/v1/discovery/search?keyword=Python&location=India&work_mode=remote",
        headers=auth_headers,
    )

    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "unsupported_filter"


@pytest.mark.parametrize(
    ("provider_error", "status", "code"),
    [
        (
            JobProviderUnauthorized("must not leak"),
            502,
            "provider_authentication_failed",
        ),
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
