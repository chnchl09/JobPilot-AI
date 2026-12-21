"""Provider-neutral job-source contracts and REST adapters."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import math
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

MAX_PROVIDER_RESPONSE_BYTES = 5 * 1024 * 1024


class JobProviderError(RuntimeError):
    """A provider request failed without exposing upstream credentials/data."""


class JobProviderUnauthorized(JobProviderError):
    """The configured provider credentials were rejected."""


class JobProviderRateLimited(JobProviderError):
    """The upstream provider rejected a request due to its quota."""


class JobProviderNotConfigured(JobProviderError):
    """No authorized provider is configured for discovery."""


class UnsupportedJobFilter(JobProviderError):
    """The configured providers cannot accurately apply a requested filter."""


@dataclass(frozen=True)
class JobSearchQuery:
    keyword: str
    location: str
    page: int = 1
    per_page: int = 20
    category: str | None = None
    experience_level: str | None = None
    work_mode: str | None = None


@dataclass(frozen=True)
class NormalizedJob:
    provider: str
    provider_job_id: str
    title: str
    company: str
    location: str
    summary: str
    url: str
    attribution: str
    category: str | None = None
    experience_level: str | None = None
    work_mode: str | None = None
    employment_type: str | None = None
    salary: str | None = None
    updated_at: str | None = None

    def to_dict(self):
        return {
            "provider": self.provider,
            "provider_job_id": self.provider_job_id,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "summary": self.summary,
            "url": self.url,
            "attribution": self.attribution,
            "category": self.category,
            "experience_level": self.experience_level,
            "work_mode": self.work_mode,
            "employment_type": self.employment_type,
            "salary": self.salary,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class ProviderPage:
    jobs: list[NormalizedJob]
    total: int
    page: int
    per_page: int


class JobProvider(ABC):
    """Interface implemented by each authorized listing provider."""

    name: str
    supported_filters: frozenset[str] = frozenset()

    @abstractmethod
    def search(self, query: JobSearchQuery) -> ProviderPage:
        """Search and normalize one page of provider listings."""


class AdzunaProvider(JobProvider):
    """India job-search adapter for Adzuna's REST API."""

    name = "Adzuna"
    country_code = "in"
    supported_filters = frozenset()

    def __init__(self, app_id: str, app_key: str, opener: Callable = urlopen,
                 timeout: float = 8.0):
        self.app_id = (app_id or "").strip()
        self.app_key = (app_key or "").strip()
        if not self.app_id or not self.app_key:
            raise JobProviderNotConfigured("Adzuna credentials are not configured")
        self.opener = opener
        self.timeout = timeout

    @property
    def endpoint(self):
        return "https://api.adzuna.com/v1/api/jobs/in/search"

    def search(self, query: JobSearchQuery) -> ProviderPage:
        params = urlencode(
            {
                "app_id": self.app_id,
                "app_key": self.app_key,
                "results_per_page": min(query.per_page, 50),
                "what": query.keyword,
                "where": query.location,
                "content-type": "application/json",
            }
        )
        request = Request(
            f"{self.endpoint}/{query.page}?{params}",
            headers={"Accept": "application/json", "User-Agent": "JobPilotAI/1.0"},
            method="GET",
        )
        try:
            with self.opener(request, timeout=self.timeout) as response:
                raw_response = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
            if len(raw_response) > MAX_PROVIDER_RESPONSE_BYTES:
                raise JobProviderError("Adzuna returned an oversized response")
            payload = json.loads(raw_response.decode("utf-8"))
        except JobProviderError:
            raise
        except HTTPError as error:
            if error.code in {401, 403}:
                raise JobProviderUnauthorized(
                    "Adzuna rejected the configured credentials"
                ) from None
            if error.code == 429:
                raise JobProviderRateLimited(
                    "Adzuna request quota was reached"
                ) from None
            raise JobProviderError("Adzuna could not complete the search") from None
        except (
            URLError,
            TimeoutError,
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ):
            raise JobProviderError("Adzuna is temporarily unavailable") from None

        if not isinstance(payload, dict) or not isinstance(
            payload.get("results"), list
        ):
            raise JobProviderError("Adzuna returned an unsupported response")
        jobs = []
        for item in payload["results"]:
            normalized = self._normalize(item)
            if normalized is not None:
                jobs.append(normalized)
        try:
            total = max(0, int(payload.get("count", len(jobs))))
        except (TypeError, ValueError):
            raise JobProviderError("Adzuna returned an unsupported response") from None
        return ProviderPage(jobs, total, query.page, query.per_page)

    @classmethod
    def _normalize(cls, item):
        if not isinstance(item, dict):
            return None
        title = cls._text(item.get("title"))
        url = cls._safe_url(item.get("redirect_url"))
        if not title or not url:
            return None

        company = cls._nested_text(item.get("company"), "display_name")
        location = cls._nested_text(item.get("location"), "display_name")
        provider_id = cls._text(item.get("id")) or url
        employment_type = " · ".join(
            value
            for value in (
                cls._text(item.get("contract_time")),
                cls._text(item.get("contract_type")),
            )
            if value
        )
        return NormalizedJob(
            provider=cls.name,
            provider_job_id=provider_id[:180],
            title=title[:200],
            company=company[:200],
            location=location[:200],
            summary=cls._text(item.get("description"))[:4_000],
            url=url,
            attribution=cls.name,
            employment_type=employment_type[:120] or None,
            salary=cls._salary(item),
            updated_at=cls._optional_text(item.get("created"), 80),
        )

    @classmethod
    def _salary(cls, item):
        minimum = cls._number(item.get("salary_min"))
        maximum = cls._number(item.get("salary_max"))
        if minimum is None and maximum is None:
            return None
        if minimum is not None and maximum is not None:
            salary = f"{minimum}–{maximum}"
        elif minimum is not None:
            salary = f"From {minimum}"
        else:
            salary = f"Up to {maximum}"
        predicted = item.get("salary_is_predicted") in (1, "1", True)
        return f"{salary} (estimated by Adzuna)" if predicted else salary

    @staticmethod
    def _number(value):
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return str(value) if 0 <= value <= 1_000_000_000_000 else None
        if not isinstance(value, float) or not math.isfinite(value):
            return None
        if not 0 <= value <= 1_000_000_000_000:
            return None
        if value.is_integer():
            return str(int(value))
        return format(value, ".15g")

    @classmethod
    def _nested_text(cls, value, field):
        if isinstance(value, dict):
            return cls._text(value.get(field))
        return cls._text(value)

    @staticmethod
    def _text(value):
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        return ""

    @classmethod
    def _optional_text(cls, value, limit):
        text = cls._text(value)
        return text[:limit] or None

    @staticmethod
    def _safe_url(value):
        if not isinstance(value, str):
            return None
        url = value.strip()
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                return None
            if parsed.username or parsed.password:
                return None
        except ValueError:
            return None
        return url[:2_048]


def configured_job_providers(environ):
    """Enable Adzuna only with credentials and explicit licence approval."""
    enabled = environ.get("ADZUNA_LISTINGS_ENABLED", "").strip().lower() == "true"
    app_id = environ.get("ADZUNA_APP_ID", "").strip()
    app_key = environ.get("ADZUNA_APP_KEY", "").strip()
    if not enabled or not app_id or not app_key:
        return []
    return [AdzunaProvider(app_id, app_key)]
