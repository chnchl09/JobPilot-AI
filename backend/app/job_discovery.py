"""Provider-neutral, on-demand job search and normalization service."""

from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.app.job_providers import (
    JobProvider,
    JobProviderError,
    JobProviderNotConfigured,
    JobSearchQuery,
    NormalizedJob,
    UnsupportedJobFilter,
)


FILTER_FIELDS = ("category", "experience_level", "work_mode")


@dataclass(frozen=True)
class DiscoveryResult:
    items: list[NormalizedJob]
    page: int
    per_page: int
    total: int | None
    has_more: bool
    duplicate_count: int
    providers: list[str]
    warnings: list[str]


class JobDiscoveryService:
    """Searches explicitly authorized adapters without persisting source jobs."""

    def __init__(self, providers: list[JobProvider]):
        self.providers = list(providers)

    def provider_capabilities(self):
        return [
            {
                "name": provider.name,
                "filters": sorted(provider.supported_filters),
            }
            for provider in self.providers
        ]

    def search(self, query: JobSearchQuery) -> DiscoveryResult:
        if not self.providers:
            raise JobProviderNotConfigured("No authorized job source is configured")
        requested_filters = {
            name for name in FILTER_FIELDS if getattr(query, name) is not None
        }
        providers = [
            provider for provider in self.providers
            if requested_filters <= provider.supported_filters
        ]
        if not providers:
            unsupported = ", ".join(sorted(requested_filters))
            raise UnsupportedJobFilter(
                f"Configured providers cannot verify these filters: {unsupported}"
            )

        pages = []
        failures = []
        for provider in providers:
            try:
                page = provider.search(query)
            except JobProviderError as error:
                failures.append((provider.name, error))
                continue
            pages.append((provider, page))
        if not pages:
            if failures:
                raise failures[0][1]
            return DiscoveryResult([], query.page, query.per_page, 0, False, 0, [], [])

        source_items = []
        seen = set()
        duplicate_count = 0
        provider_totals = []
        has_more = False
        for provider, page in pages:
            provider_totals.append(page.total)
            has_more = has_more or page.total > page.page * page.per_page
            current_source_items = []
            for job in page.jobs:
                if not isinstance(job, NormalizedJob):
                    continue
                if not _matches_filters(job, query):
                    continue
                key_id = f"id:{job.provider.casefold()}:{job.provider_job_id.casefold()}"
                key_url = f"url:{_canonical_url(job.url)}"
                if key_id in seen or key_url in seen:
                    duplicate_count += 1
                    continue
                seen.add(key_id)
                seen.add(key_url)
                current_source_items.append(job)
            source_items.append(current_source_items)

        items = []
        max_source_count = max((len(source) for source in source_items), default=0)
        for index in range(max_source_count):
            for source in source_items:
                if index < len(source):
                    items.append(source[index])

        warnings = ["One or more job sources were unavailable."] if failures else []
        return DiscoveryResult(
            items=items[:query.per_page],
            page=query.page,
            per_page=query.per_page,
            total=provider_totals[0] if len(provider_totals) == 1 else None,
            has_more=has_more or len(items) > query.per_page,
            duplicate_count=duplicate_count,
            providers=[provider.name for provider, _page in pages],
            warnings=warnings,
        )


def _matches_filters(job, query):
    return all(
        requested is None or (actual or "").casefold() == requested.casefold()
        for actual, requested in (
            (job.category, query.category),
            (job.experience_level, query.experience_level),
            (job.work_mode, query.work_mode),
        )
    )


def _canonical_url(value):
    try:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname:
            return value
        host = parsed.hostname.casefold()
        port = f":{parsed.port}" if parsed.port else ""
        query = urlencode(
            [
                (key, item)
                for key, item in parse_qsl(parsed.query, keep_blank_values=True)
                if not key.casefold().startswith("utm_")
            ]
        )
        return urlunsplit(("https", host + port, parsed.path.rstrip("/"), query, ""))
    except (AttributeError, ValueError):
        return value
