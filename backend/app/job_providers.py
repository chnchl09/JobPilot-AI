"""Authorized job-source adapter contracts and Jooble REST adapter."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import re
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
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


class JoobleProvider(JobProvider):
    """Jooble REST API adapter, enabled only with a registered regional key."""

    name = "Jooble"
    supported_filters = frozenset()

    def __init__(self, api_key: str, country_code: str, opener: Callable = urlopen,
                 timeout: float = 8.0):
        self.api_key = (api_key or "").strip()
        self.country_code = (country_code or "").strip().lower()
        if not self.api_key:
            raise JobProviderNotConfigured("Jooble credentials are not configured")
        if not re.fullmatch(r"[a-z]{2}", self.country_code):
            raise ValueError("JOOBLE_COUNTRY must be a two-letter country code")
        self.opener = opener
        self.timeout = timeout

    @property
    def endpoint(self):
        domain = "jooble.org" if self.country_code == "us" else (
            f"{self.country_code}.jooble.org"
        )
        return f"https://{domain}/api/{quote(self.api_key, safe='')}"

    def search(self, query: JobSearchQuery) -> ProviderPage:
        request_body = json.dumps(
            {
                "keywords": query.keyword,
                "location": query.location,
                "page": str(query.page),
                "ResultOnPage": query.per_page,
                "companysearch": False,
            }
        ).encode("utf-8")
        request = Request(
            self.endpoint,
            data=request_body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with self.opener(request, timeout=self.timeout) as response:
                raw_response = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
            if len(raw_response) > MAX_PROVIDER_RESPONSE_BYTES:
                raise JobProviderError("Jooble returned an oversized response")
            payload = json.loads(raw_response.decode("utf-8"))
        except JobProviderError:
            raise
        except HTTPError as error:
            if error.code == 403:
                raise JobProviderUnauthorized("Jooble rejected the configured credentials") from None
            if error.code == 429:
                raise JobProviderRateLimited("Jooble request quota was reached") from None
            raise JobProviderError("Jooble could not complete the search") from None
        except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise JobProviderError("Jooble is temporarily unavailable") from None

        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise JobProviderError("Jooble returned an unsupported response")
        jobs = []
        for item in payload["jobs"]:
            normalized = self._normalize(item)
            if normalized is not None:
                jobs.append(normalized)
        try:
            total = max(0, int(payload.get("totalCount", len(jobs))))
        except (TypeError, ValueError):
            raise JobProviderError("Jooble returned an unsupported response") from None
        return ProviderPage(jobs, total, query.page, query.per_page)

    @classmethod
    def _normalize(cls, item):
        if not isinstance(item, dict):
            return None
        title = cls._text(item.get("title"))
        company = cls._text(item.get("company"))
        url = cls._safe_https_url(item.get("link"))
        if not title or not company or not url:
            return None
        provider_id = cls._text(item.get("id")) or url
        original_source = cls._text(item.get("source"))
        attribution = "Jooble" + (f" · {original_source}" if original_source else "")
        return NormalizedJob(
            provider=cls.name,
            provider_job_id=provider_id[:180],
            title=title[:200],
            company=company[:200],
            location=cls._text(item.get("location"))[:200],
            summary=cls._text(item.get("snippet"))[:4_000],
            url=url,
            attribution=attribution[:300],
            employment_type=cls._optional_text(item.get("type"), 120),
            salary=cls._optional_text(item.get("salary"), 160),
            updated_at=cls._optional_text(item.get("updated"), 80),
        )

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
    def _safe_https_url(value):
        if not isinstance(value, str):
            return None
        url = value.strip()
        try:
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname:
                return None
            if parsed.username or parsed.password:
                return None
        except ValueError:
            return None
        return url[:2_048]


def configured_job_providers(environ):
    """Build adapters only when a registered key and matching region exist."""
    key = environ.get("JOOBLE_API_KEY", "").strip()
    country = environ.get("JOOBLE_COUNTRY", "").strip()
    if not key and not country:
        return []
    if not key or not country:
        return []
    return [JoobleProvider(key, country)]
