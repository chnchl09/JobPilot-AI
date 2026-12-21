# JobPilot AI — Project Status and Engineering Assessment

**Status date:** 2026-12-21
**Base commit:** local `master`, `4676a74` (`feat: complete JobPilot backend MVP and tests`)
**Current worktree:** Adzuna India adapter, attribution UI, and mocked tests are complete locally; account access and licensing are unverified, listings are disabled, and no live Adzuna request has been made.
**Scope:** current implementation status and remaining roadmap.

> The linked GitHub repository could not be opened from this environment. Findings describe the local worktree. No deployment to a live PostgreSQL/Redis service has been performed.

## 1. Actual project purpose

The product direction is an AI-assisted job discovery, matching, resume support, and application management platform for IT and teaching professionals. The repository currently implements a **full-stack job-tracking MVP**, not the complete product. Its live functionality is a responsive browser dashboard, account registration/login, token-protected job application CRUD, and database-aware health checks. Local tests use SQLite; production configuration requires PostgreSQL.

Gemini/LangGraph workflows and phrase matching are implemented; live Gemini calls have not been verified. JP-004 provides a provider-neutral discovery service, authenticated search endpoints, a Flask-served discovery page, and an Adzuna India adapter. Adzuna listings require server credentials and an explicit licensing gate, which defaults off. There is no separate React toolchain or external application submission. Candidate profiles, preferences, resumes, tracking, matching, and draft assistance have integrated UI flows. The app does not invent vacancies.

## 2. Current architecture

```text
Waitress WSGI entry point (backend/run.py)
  └── Flask application factory (backend/app/__init__.py)
       ├── API v1 blueprint (backend/app/api/v1/__init__.py)
       ├── SQLAlchemy extension and Alembic integration (backend/app/database.py)
       ├── ORM entities (backend/app/models.py)
       ├── Bearer-token helpers (backend/app/security.py)
       ├── Auth rate limiter (backend/app/rate_limit.py)
       └── Request and job validation (backend/app/validation.py)
  └── Alembic migrations (migrations/)
```

- `create_app(test_config=None)` loads local dotenv settings outside production, configures request limits and database/rate-limit backends, registers extensions and the v1 blueprint, and installs JSON error handlers and response headers.
- SQLAlchemy models represent users, access tokens, and job applications. Alembic/Flask-Migrate owns schema changes; the app does not create or mutate production tables on startup.
- Passwords use Werkzeug password hashing. Random bearer tokens are returned to clients while only SHA-256 token digests are stored. Tokens expire after 12 hours and logout revokes the current token.
- Job queries are scoped to the authenticated user. Job payloads are validated before inserts and updates.
- Login and registration have per-IP limits. Production requires a shared `rediss://` storage URI; local tests and development use memory storage.
- `TRUSTED_PROXY_COUNT` is opt-in and configures Werkzeug `ProxyFix` for forwarded client IP/protocol headers.
- Waitress serves the app. The host, port, and thread count can be configured through environment variables.
- Tests use Flask's test client and a separate temporary SQLite database per app fixture.

## 3. Implemented functionality

| Area | Implemented behavior |
| --- | --- |
| Health | `GET /api/v1/health` checks configured database access and reports service/database status. |
| Accounts | Register, log in, fetch the current account, and log out. |
| Authentication | Bearer-token authentication, expiry, logout revocation, generic incorrect-credential response. |
| Abuse protection | Login and registration have per-IP rate limits; 429 responses include `Retry-After`. Production requires a TLS Redis limiter store. |
| Job tracking | Create, list, filter, paginate, read, update, and delete a user's own application records. |
| Job fields | Company, title, location, URL, status, notes, application date, and timestamps. |
| Validation | Email/password checks, allowed job statuses, field-length checks, HTTP(S) URL scheme checks, ISO date validation, and pagination bounds. |
| HTTP behavior | JSON error responses for common 400/404/405/413/500 conditions, preserving the 405 `Allow` header; 1 MiB request limit. |
| Runtime | Local `.env` loading; Waitress listener configuration; configurable trusted proxy count (default off); production requires PostgreSQL. |
| Web frontend | Landing, registration/login, overview, discovery search, application list/details/create/edit, profile, resume library, matching, AI assistance, settings, and logout views served at `/`. |
| Resume management | Authenticated PDF/DOCX/TXT upload, extraction, metadata, text preview, download, and delete. |
| Matching | Exact phrase overlap for candidate-entered skills, teaching subjects, and target roles with matched/missing evidence. |
| Job discovery | Authenticated provider status/search API; India Adzuna adapter; per-listing Adzuna attribution; server-only credentials; explicit disabled-by-default licence gate; duplicate detection; sanitized provider errors; no listings fabricated or stored. |
| AI assistance | Consent-gated Gemini/LangGraph resume analysis, job-description analysis, resume suggestions, cover-letter drafts, and recruiter messages. Requires server API key; live calls not verified. |
| Persistence | SQLAlchemy models for users, access tokens, job applications, candidate profiles, and resumes; additive Alembic migrations; no startup schema creation. |
| CI and tests | GitHub Actions checks dependency consistency, validates Python/migration compilation, and runs pytest with coverage on pushes and pull requests to `main` and `master`. |

Current API routes:

| Method | Route | Authentication |
| --- | --- | --- |
| GET | `/api/v1/health` | No |
| POST | `/api/v1/auth/register` | No |
| POST | `/api/v1/auth/login` | No |
| GET | `/api/v1/auth/me` | Bearer token |
| POST | `/api/v1/auth/logout` | Bearer token |
| GET | `/api/v1/jobs` | Bearer token |
| POST | `/api/v1/jobs` | Bearer token |
| GET | `/api/v1/jobs/<job_id>` | Bearer token |
| PATCH | `/api/v1/jobs/<job_id>` | Bearer token |
| DELETE | `/api/v1/jobs/<job_id>` | Bearer token |
| GET | `/api/v1/profile` | Bearer token |
| PUT | `/api/v1/profile` | Bearer token |
| GET | `/api/v1/discovery/providers` | Bearer token |
| GET | `/api/v1/discovery/search` | Bearer token |
| GET/POST | `/api/v1/resumes` | Bearer token |
| GET/DELETE | `/api/v1/resumes/<id>` | Bearer token |
| GET | `/api/v1/resumes/<id>/text` | Bearer token |
| GET | `/api/v1/resumes/<id>/file` | Bearer token |
| POST | `/api/v1/matches/score` | Bearer token |
| GET | `/api/v1/ai/status` | Bearer token |
| POST | `/api/v1/ai/assist` | Bearer token |

## 4. JP-004 provider research and architecture

Provider research was reviewed on 2026-12-21 and is detailed in [docs/JOB_PROVIDER_RESEARCH.md](docs/JOB_PROVIDER_RESEARCH.md). Adzuna's India API supports keyword/location search and requires `app_id`/`app_key`; its terms require a linked 116 × 23 pixel Adzuna label on each displayed advert. A licence is required after the 14-day commercial validation trial for ongoing revenue- or lead-generating product use. Account-specific quota and price are not published as universal values. The previous Jooble India request returned 403; Jooble is no longer selected. Public Adzuna listings remain disabled pending registration, accepted credentials, and written licence confirmation.

| Integration decision | Current implementation |
| --- | --- |
| Provider interface | Abstract adapter contract in `backend/app/job_providers.py`; adapters declare their supported filters. |
| Live adapter | Adzuna India REST adapter uses server-side `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. It is built by configuration only when both values exist and `ADZUNA_LISTINGS_ENABLED=true`; the example environment defaults to false. |
| Search service | On-demand provider fan-out, source-preserving normalized records, paging, deduplication by provider ID/canonical HTTPS URL, explicit filter capability checks, and sanitized provider errors. |
| Persistence | No listings table was added. Existing `JobApplication` remains the candidate-owned tracker. |
| API/UI | Authenticated provider status and search endpoints plus a search/filter/results UI with external source links and a user-initiated ?Track this job? action. |
| Known filter boundary | The Adzuna adapter currently searches by keyword/location only. Category, experience-level, and work-mode fields are not inferred from descriptions; unsupported filter requests return `unsupported_filter`. |
| Attribution and licensing | Every result card shows a linked Adzuna label sized at least 116 × 23 pixels. The listing gate stays off until the written commercial/product licence is confirmed. |
| Live evidence | Adapter and route tests use dummy credentials and mock HTTP responses. No live Adzuna request has been made. |

## 5. Missing product and platform features

- Structured education and employment history plus a versioned IT/teaching skills taxonomy; core candidate profile/preferences are implemented.
- Secure managed object storage, OCR for image-only documents, resume version history, and retention workflows. Local protected-disk storage and consent-gated AI analysis are implemented.
- OCR for image-only resumes, structured AI output validation, provider-enabled live verification, and AI evaluation fixtures.
- Adzuna account registration, accepted credentials, account-specific quota validation, written product/commercial licence, and live smoke verification. Public listing access remains disabled.
- Richer job compatibility scoring and personalized recommendations. Current score is explicitly limited to exact phrase coverage.
- RAG/ChromaDB; current user resume/job text is passed directly to the workflow, with no shared retrieval corpus.
- Explicit human approval and audit history before any external application submission. No application automation exists today.
- Live discovery results are blocked until Adzuna credentials and the explicit licence gate are enabled after written permission. The search UI and service are connected and return explicit provider-unavailable errors while the gate is off.
- Live PostgreSQL integration verification, provider deployment, and migration/restore rehearsal.
- Email verification, password reset, account deletion/export, and refresh-token/session management. Basic login/register throttling is implemented.
- Production hosting configuration, HTTPS/proxy settings, deployment pipeline, monitoring, and documented backup/restore drills.

## 6. Current folder structure

```text
.
|-- .github/workflows/ci.yml
|-- docs/JOB_PROVIDER_RESEARCH.md
|-- migrations/
|   |-- env.py
|   `-- versions/
|       |-- f75d61aeeb6a_initial_production_schema.py
|       |-- c4a7e2b19f30_add_candidate_profiles.py
|       `-- b53e1d7a9042_add_resume_storage.py
|-- backend/
|   |-- run.py
|   |-- app/
|   |   |-- __init__.py
|   |   |-- api/v1/__init__.py
|   |   |-- database.py
|   |   |-- models.py
|   |   |-- security.py
|   |   |-- validation.py
|   |   |-- resume_service.py
|   |   |-- matching.py
|   |   |-- ai_service.py
|   |   |-- job_providers.py
|   |   |-- job_discovery.py
|   |   |-- rate_limit.py
|   |   |-- static/app.css
|   |   |-- static/app.js
|   |   `-- templates/index.html
|   `-- tests/
|       |-- conftest.py
|       |-- test_auth.py
|       |-- test_database.py
|       |-- test_health.py
|       |-- test_jobs.py
|       |-- test_matching.py
|       |-- test_profile.py
|       |-- test_resumes.py
|       |-- test_ai.py
|       |-- test_job_discovery.py
|       `-- test_runner.py
|-- .coveragerc
|-- .env.example
|-- PROJECT_STATUS.md
|-- pytest.ini
|-- README.md
`-- requirements.txt
```

There is no separate frontend runtime, deployment directory, or background task worker in this checkout. AI and discovery workflows are implemented in `backend/app/ai_service.py` and `backend/app/job_discovery.py`.
## 7. Technology and dependencies

| Technology | Current use/status |
| --- | --- |
| Python 3.14 | Current local and CI target. |
| Flask | Application factory, API routing, request lifecycle, JSON responses. |
| SQLite | Local development and isolated tests only. |
| PostgreSQL / psycopg | Production database target; no live service was available for integration verification. |
| SQLAlchemy / Flask-Migrate / Alembic | ORM and versioned schema migration path. |
| Flask-Limiter / Redis | Per-IP authentication rate limits; production config requires TLS Redis. |
| Werkzeug | Password hashing and Flask's WSGI/HTTP support. |
| Waitress | WSGI server; configured for Windows/Linux runtime use. |
| python-dotenv | Local `.env` loading. |
| pytest / pytest-cov / coverage | Test suite and coverage reporting. |
| GitHub Actions | One CI workflow for dependency installation and pytest. |
| Frontend | Flask-served HTML/CSS/JavaScript; no separate frontend runtime or Node dependencies. |
| Resume parsing | pypdf for PDFs; standard-library ZIP/XML parsing for DOCX; strict UTF-8 for TXT. |
| Gemini / LangGraph | SDK-backed consent-gated generation workflow; requires server-side key. ChromaDB is not used. |

`requirements.txt` pins direct runtime and test dependencies; provider HTTP uses Python standard library modules. No package lock or separate development dependency file exists. There is no Docker configuration, consistent with the project's current no-Docker constraint.

## 8. Testing and CI status

- Test files cover authentication, job tracking, health/errors/routing, profile/resume workflows, AI service behavior, discovery normalization, provider failures, and runner configuration.
- Fixtures create a new app and SQLite file for each test; the client and account fixtures build on the same app instance.
- `pytest.ini` automatically runs coverage for `backend.app` and prints missing lines. `.coveragerc` enforces an 80% minimum.
- Latest local verification: **130 passed, 0 failed; 90.45% application coverage**. The configured source is `backend.app` (1,152 statements, 110 missed), above the 80% threshold. API coverage is 90%, provider adapter 89%, discovery service 93%, AI workflow 100%, and resume parsing 80%.
- Migration upgrade and autogeneration consistency, including profiles and resume records, were checked against an isolated SQLite database. This does not prove behavior against a live PostgreSQL service.
- `backend.run.py` is outside the configured coverage source (`backend.app`), although `test_runner.py` tests its Waitress configuration. The updated workflow has not been observed running on GitHub during this audit.
- CI runs dependency consistency, Python/migration compilation, and pytest/coverage. It does not run lint/type checks, dependency vulnerability checks, integration tests against PostgreSQL, live third-party provider tests, browser automation, image builds, or deployment.

## 9. Security and engineering considerations

### Existing safeguards

- Passwords are not stored in plaintext; raw bearer tokens are not stored in the database.
- SQL values are parameterized. Dynamic SQL fragments in job listing use fixed application-owned clauses and parameterized user values.
- Job reads and writes include the authenticated user's ID, and a test verifies cross-user job lookup is hidden as 404.
- Authentication errors avoid stating whether an account or password was incorrect.
- API responses include `no-store`, `nosniff`, and a referrer policy; requests are capped at 1 MiB.
- `.env` and SQLite database files are gitignored. The example environment file contains configuration values, not credentials.
- AI requests require explicit consent before sending text to Google; generated material is clearly marked for review. There is no external submission code, so human approval is not bypassed by current behavior.

### Risks and gaps to address before public production use

1. **Database rollout:** PostgreSQL is the production target and SQLite remains a local/test option. A live PostgreSQL migration, compatibility, backup, and restore rehearsal remains necessary before launch.
2. **Authentication lifecycle:** login/register are throttled, but email ownership verification, password reset, refresh-token/session management, and account deletion are absent.
3. **Public serving:** Waitress is configured, but HTTPS, proxy trust, host deployment, secret/setting management, and monitoring are platform responsibilities and not configured here.
4. **Data lifecycle:** backups, restore testing, retention, candidate consent, and deletion/export behavior are not defined. Resume and job-search data will be sensitive personal data.
5. **AI trust and provenance:** prompts treat source text as untrusted, API calls are consent-gated, and generated drafts require review. Provider output can still be wrong; no external application is submitted. Adzuna listings remain disabled until account access and product licensing are confirmed.
6. **Dependency maintenance:** versions are pinned, but no Dependabot/Renovate policy, software bill of materials, or dependency security scan is present.
7. **Coverage boundaries:** current total is 90.45%; API/validation branches remain uncovered. Coverage alone does not establish correctness or security.

## 10. Prioritized Jira-style development backlog

The legacy backlog below assigned JP-004 to PostgreSQL foundations before the current user-assigned JP-004 discovery task. Treat the provider task documented above as the active JP-004; reconcile the legacy Jira identifiers before scheduling its remaining entries. Tasks are intentionally small and ordered by dependency. Do not start advanced AI work before data, profile, and source foundations are reviewable.

| Jira | Priority | Task | Dependencies | Completion evidence |
| --- | --- | --- | --- | --- |
| JP-003 | P0 | Add API contract tests for remaining validation/auth/error branches and publish coverage as a CI artifact or summary. | JP-002 | Negative cases are tested; CI clearly reports threshold and missing lines. |
| JP-004 | P0 | Define PostgreSQL configuration and SQLAlchemy model boundary while preserving the current API contract. | JP-002 | Implemented locally; needs a live PostgreSQL integration run. |
| JP-005 | P0 | Add Alembic migrations and a migration/rollback workflow for users, tokens, and job applications. | JP-004 | Baseline migration implemented and checked on SQLite; PostgreSQL rollout/restore rehearsal remains. |
| JP-006 | P0 | Complete auth hardening: email verification, password reset, and token/session lifecycle policy. | JP-004 | Register/login rate limits implemented; remaining lifecycle features are open. |
| JP-007 | P1 | Add candidate profile and preferences API with validation and ownership rules. | JP-004, JP-006 | Implemented locally with account isolation tests and additive migration. |
| JP-008 | P1 | Define shared skills/role taxonomy for IT and teaching roles, including PGT/TGT/PRT and subject tags. | JP-007 | Versioned taxonomy, validation tests, examples for both target groups. |
| JP-009 | P1 | Add resume upload metadata and secure storage adapter interface; define file type/size/retention rules. | JP-004, JP-007 | PDF/DOCX/TXT local upload, ownership, size/type checks, extraction, download, delete, and tests implemented; managed storage/retention remain. |
| JP-010 | P1 | Implement resume text extraction as a replaceable parser service with structured output and failure states. | JP-009 | PDF/DOCX/TXT text extraction and explicit no-text status implemented; OCR and structured analysis remain. |
| JP-011 | P1 | Complete Adzuna account registration, written product licence, and controlled live validation. | JP-004, JP-008 | Adapter, attribution, and mocked tests are implemented; provider approval, account quota, accepted credentials, and live smoke result remain. |
| JP-012 | P1 | Normalize and deduplicate source listings while preserving provenance and freshness. | JP-011 | Normalization, pagination, source links, and duplicate tests are implemented; provider refresh/retention policy remains tied to licence approval. |
| JP-013 | P1 | Implement transparent job-match scoring from explicit profile/job evidence. | JP-007, JP-008, JP-012 | Basic deterministic phrase coverage with matched/missing signals implemented; taxonomy-based scoring and provider listings remain. |
| JP-014 | P2 | Add Gemini client boundary, configuration, timeout/error handling, and prompt safety policy. | JP-007, JP-010, JP-013 | SDK/config/timeouts and mocked LangGraph path implemented; no live key/service verification. |
| JP-015 | P2 | Add AI resume analysis/optimization and cover-letter/message generation grounded in candidate/job data. | JP-014 | Consent-gated draft endpoints/UI implemented; output evaluation and live provider verification remain. |
| JP-016 | P2 | Add LangGraph workflows for discovery/match/assist with explicit state, retries, and checkpoints. | JP-011–JP-015 | Workflow state tests and failure/restart behavior; no external submit side effect. |
| JP-017 | P2 | Add RAG only for a defined corpus/use case; introduce ChromaDB behind a retrieval interface. | JP-014, JP-016 | Relevance/grounding evaluation set, metadata filters, deletion behavior, and no cross-user retrieval. |
| JP-018 | P2 | Add application workflow states, activity/audit history, and user-confirmed application readiness. | JP-007, JP-012 | Transition policy and audit tests; external submission remains disabled pending approval UX. |
| JP-019 | P2 | Expand the Flask-served dashboard to profile, discovery, matching evidence, resume assistance, and tracking as backend features become available. | JP-007, JP-013, JP-015, JP-018 | Accessible user flows integrated with API; no secrets in browser bundle. |
| JP-020 | P3 | Implement human approval and submission adapter for an explicitly authorized channel, with idempotency and audit. | JP-018, JP-019 | A user must approve each submission; tests prove no submit without approval and retries do not duplicate. |
| JP-021 | P3 | Add production observability, deployment configuration, backup/restore runbooks, and provider-specific release workflow. | JP-004–JP-020 | Staging deployment, health/readiness checks, restore exercise, secrets policy, rollback procedure. |

### Suggested execution order

1. Complete remaining API negative-path tests and publish coverage in CI (JP-003).
2. Verify migrations and deployment operations against real PostgreSQL and Redis services (JP-004?JP-005, JP-021).
3. Add account lifecycle controls, profile taxonomy, retention, and export/deletion flows (JP-006, JP-008).
4. Complete Adzuna account approval, written licensing, and quota confirmation, then run a controlled live smoke search (JP-011); keep public listings disabled until complete.
5. Improve evidence-based matching and evaluate AI outputs with representative cases (JP-013?JP-015).
6. Build auditable application readiness and approval flows only after selecting a permitted submission channel (JP-018?JP-020).

## 11. Risks, assumptions, and decision points

- The repository has no product wireframes, API contract, database deployment target, or object-storage target. Adzuna is the selected source; account approval and product licensing remain outstanding.
- Gemini model, regional/data handling expectations, request budget, and user-consent language need product decisions before implementation.
- Job-source terms and access methods must be reviewed per source; scraping is not assumed to be authorized.
- Resume retention, deletion, export, and use in AI prompts require an explicit privacy policy and data lifecycle design.
- PostgreSQL service validation and future frontend feature work should proceed in isolated tasks and keep CI green at each step.
- The GitHub page could not be checked during this audit; compare this assessment with remote `master` before planning implementation if remote state has moved.

## 12. Recommended next Jira task

**JP-004 follow-up: Register and authorize a regional provider account, configure its server-side key, and run a real smoke search. Confirm product display/attribution rights and quota with the provider before enabling public listings. Current adapter contract tests use mock responses only.
