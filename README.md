# JobPilot AI

JobPilot is a Flask web app and API for managing a personal job search. It includes account registration/login, private job tracking, candidate profile/preferences, resume extraction, deterministic profile phrase matching, and optional consent-gated Gemini assistance. JP-004 provides a provider-neutral discovery service with an Adzuna India adapter. Adzuna listings are disabled by default and require server-side credentials plus an explicit licence gate. The app never invents listings or submits applications externally.

## Requirements and local setup

- Python 3.14
- PowerShell 5.1 on Windows (the commands below use the project virtual environment)

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m flask --app backend.run db upgrade
python -m backend.run
```

The app loads `.env` for local settings. The local Waitress WSGI server listens on `127.0.0.1:5000` by default. Set `PORT`, `HOST`, or `WAITRESS_THREADS` to adjust its listener; a deployment normally sets `HOST=0.0.0.0` behind its HTTPS proxy. Local development uses SQLite by default. Run migrations before starting the service; the app no longer creates or changes tables at startup.

Open `http://127.0.0.1:5000/` for the public landing page. Sign in or register to open the dashboard. The workspace includes job application list/create/edit/details, candidate profile and preferences, and session settings. The same Flask process serves the frontend and `/api/v1` backend, so local setup does not require a separate frontend server or Node.js toolchain. The browser keeps the bearer token in memory for the active page; refreshing the page requires signing in again.

## API

All routes are under `/api/v1`. JSON errors use `{ "error": { "code": "...", "message": "..." } }`.

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | No | Check API and configured database availability |
| POST | `/auth/register` | No | Create an account and return a bearer token |
| POST | `/auth/login` | No | Verify credentials and issue a bearer token |
| GET | `/auth/me` | Bearer | Return the current account |
| POST | `/auth/logout` | Bearer | Revoke the current token |
| GET | `/profile` | Bearer | Read the current candidate profile and job preferences |
| PUT | `/profile` | Bearer | Create or update the current candidate profile and preferences |
| GET | `/resumes` | Bearer | List the current user's private resume metadata |
| POST | `/resumes` | Bearer | Upload and extract PDF, DOCX, or UTF-8 TXT resume text |
| GET | `/resumes/<id>` | Bearer | Read owned resume metadata |
| GET | `/resumes/<id>/text` | Bearer | Read extracted text from an owned resume |
| GET | `/resumes/<id>/file` | Bearer | Download an owned resume |
| DELETE | `/resumes/<id>` | Bearer | Delete an owned resume and its stored file |
| POST | `/matches/score` | Bearer | Compare saved profile phrases with a job description supplied by the user |
| GET | `/discovery/providers` | Bearer | List configured provider names and explicit filter capabilities |
| GET | `/discovery/search` | Bearer | Search authorized providers by keyword/location with supported filters and pagination |
| GET | `/ai/status` | Bearer | Check whether the server has Gemini configured |
| POST | `/ai/assist` | Bearer | Run a consent-gated LangGraph/Gemini draft workflow |
| GET | `/jobs` | Bearer | List owned jobs; supports `status`, `limit`, `offset` |
| POST | `/jobs` | Bearer | Create a job application |
| GET | `/jobs/<id>` | Bearer | Read an owned job |
| PATCH | `/jobs/<id>` | Bearer | Update an owned job |
| DELETE | `/jobs/<id>` | Bearer | Delete an owned job |

Register with:

```json
{
  "email": "you@example.com",
  "password": "a-long-unique-passphrase"
}
```

Job creation accepts required `company` and `title` fields. Optional fields are `location`, `url`, `notes`, `applied_on` (`YYYY-MM-DD`), and `status`. Status values are `saved`, `applied`, `interviewing`, `offer`, `rejected`, and `withdrawn`. New jobs default to `saved`.

Send the returned token on protected requests:

```text
Authorization: Bearer <token>
```

Tokens expire after 12 hours. Logout revokes the token immediately. Passwords and bearer tokens are stored as one-way hashes; responses do not return password hashes.

## Configuration and deployment notes

`DATABASE_URL` selects the database. Production mode (`APP_ENV=production`) requires PostgreSQL and the `psycopg` driver; a missing or SQLite URL fails during startup. A standard `postgresql://` URL is adapted to `postgresql+psycopg://`. For local development, leave `DATABASE_URL` empty and optionally set `JOBPILOT_DATABASE`; the default SQLite file is `backend/instance/jobpilot.sqlite3`.

Login and registration are rate limited. Local development uses an in-memory counter. Production requires `RATELIMIT_STORAGE_URI` to be a TLS Redis URL (`rediss://...`) so limits are shared across Waitress workers and application instances. Store the Redis URL in the hosting secret manager, not source control. `TRUSTED_PROXY_COUNT` defaults to zero. Set it only to the exact number of trusted reverse proxies that overwrite forwarded headers; otherwise client IP spoofing could bypass rate limits.

Use Alembic through Flask-Migrate to apply schema changes:

```powershell
python -m flask --app backend.run db upgrade
python -m flask --app backend.run db current
```

Review generated migration files before applying them to a production database. Back up an existing database first. An existing database created by the earlier SQLite MVP has no Alembic revision; after verifying its schema matches the initial migration, record that baseline with `python -m flask --app backend.run db stamp f75d61aeeb6a` instead of running the initial create-tables migration against existing tables. Moving existing SQLite data into a new PostgreSQL database is not automated yet.

JSON requests are limited to 1 MiB. Resume uploads accept PDF, DOCX, or UTF-8 TXT files up to 5 MiB; extracted text is capped at 100,000 characters and stored only for the owning account. Local files go under `backend/instance/resumes` by default. Production must set `RESUME_STORAGE_DIR` to an absolute persistent volume path; this local filesystem adapter is not a substitute for encrypted managed object storage.

Job discovery uses Adzuna's India search endpoint (`in`). Register at [developer.adzuna.com](https://developer.adzuna.com/) to receive an `app_id` and `app_key`, then store them server-side as `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` in `.env` or the hosting secret manager. Keep `ADZUNA_LISTINGS_ENABLED=false` until Adzuna has confirmed the required product licence in writing. The API terms require an Adzuna attribution link on each displayed advert, define the free key as evaluation access, and require a licence after the 14-day commercial trial for revenue- or lead-generating products. Account-specific request limits are shown in the Adzuna account; no universal quota is published. See [provider research and access notes](docs/JOB_PROVIDER_RESEARCH.md).

To enable AI assistance, set `GEMINI_API_KEY` in the local `.env` or hosting secret manager and optionally set `GEMINI_MODEL`. The key stays on the server. AI requests require an explicit consent flag; the UI explains that the selected resume, relevant profile details, and pasted job description may be sent to Google Gemini. Generated text is returned as a draft and must be reviewed. The matching endpoint is deterministic phrase overlap over candidate-entered skills, teaching subjects, and target roles; it is not a prediction. RAG is not used because the current user-selected resume and job description fit directly in a request and there is no separate retrieval corpus.

For job discovery, see [JOB_PROVIDER_RESEARCH.md](docs/JOB_PROVIDER_RESEARCH.md). The Adzuna adapter currently searches by keyword and location and does not infer category, experience, or work-mode values. Provider listings are searched on demand and are not stored as job entities; an authenticated candidate can save one to the existing account-scoped tracker. Tests use mock responses only; they do not call Adzuna live.

The app uses SQLAlchemy models and parameterized ORM queries, scopes job and resume queries to the authenticated account, and returns a database-aware health result. Waitress is the WSGI server and can run on Windows or Linux. A public deployment still needs HTTPS termination, monitoring, backup/restore procedures, and a hosting-specific deployment pipeline. Do not expose bearer tokens, Redis URLs, database URLs, resume content, or resume files in logs or URLs.

## Tests and coverage

Run the full suite from PowerShell:

```powershell
python -m pytest -v
```

Pytest creates a separate temporary SQLite file for every test. Coverage reports the application package and fails below 80%. The executable launcher `backend/run.py` is outside the measured application package because importing it is a server entry point, not a unit-level service operation. AI provider tests mock the Gemini SDK, including configured success and sanitized provider failure; they do not call Google live. Discovery provider and API behavior are covered with mocked providers. No live job-provider call is made by tests.

GitHub Actions checks dependency consistency with `pip check`, compiles the backend and migration files, and runs pytest with coverage on pushes and pull requests to `main` and `master`. The tests exercise migrations against isolated SQLite databases. They do not establish PostgreSQL or Redis production compatibility.
