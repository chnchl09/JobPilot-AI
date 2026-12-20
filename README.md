# JobPilot AI

JobPilot is a Flask API for managing a personal job search. This repository currently delivers the backend MVP: account registration and login, bearer-token authentication, and private job application tracking. The API does not call an AI provider; resume parsing, recommendations, and automated job discovery are not part of this implementation.

## Requirements and local setup

- Python 3.14
- PowerShell 5.1 on Windows (the commands below use the project virtual environment)

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m backend.run
```

The app loads `.env` for local settings. The local Waitress WSGI server listens on `127.0.0.1:5000` by default. Set `PORT`, `HOST`, or `WAITRESS_THREADS` to adjust its listener; a deployment normally sets `HOST=0.0.0.0` behind its HTTPS proxy. The database file and its parent directory are created on first startup. Keep the database file on persistent storage; losing it loses accounts, tokens, and job records.

## API

All routes are under `/api/v1`. JSON errors use `{ "error": { "code": "...", "message": "..." } }`.

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | No | Check API and SQLite availability |
| POST | `/auth/register` | No | Create an account and return a bearer token |
| POST | `/auth/login` | No | Verify credentials and issue a bearer token |
| GET | `/auth/me` | Bearer | Return the current account |
| POST | `/auth/logout` | Bearer | Revoke the current token |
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

`JOBPILOT_DATABASE` sets the SQLite file location. For local development, the default is `backend/instance/jobpilot.sqlite3`. Configure a writable persistent disk for deployments and back up that file. SQLite is appropriate for a small single-node MVP; use a managed relational database and a migration system before scaling to multiple application instances or making schema changes in production.

The app enforces a 1 MiB request limit, parameterizes SQL values, scopes job queries to the authenticated account, and returns a database-aware health result. Waitress is the production WSGI server and can run on Windows or Linux. A public deployment still needs HTTPS termination, request rate limiting, monitoring, backup/restore procedures, and a hosting-specific deployment pipeline. Do not expose bearer tokens in logs or URLs.

## Tests and coverage

Run the full suite from PowerShell:

```powershell
python -m pytest -v
```

Pytest creates a separate temporary SQLite file for every test. Coverage reports the application package and fails below 80%. The executable launcher `backend/run.py` is outside the measured application package because importing it is a server entry point, not a unit-level service operation.

GitHub Actions runs the same pytest command on pushes and pull requests to `main` and `master`.
