import sqlite3

from flask import Blueprint, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from backend.app.database import get_db
from backend.app.security import issue_token, new_id, now, require_authentication
from backend.app.validation import (
    JOB_STATUSES,
    parse_job_payload,
    validate_email,
    validate_password,
)


api_bp = Blueprint("api_v1", __name__)
JOB_FIELDS = {"company", "title", "location", "url", "status", "notes", "applied_on"}


def error_response(code, message, status):
    return jsonify(error={"code": code, "message": message}), status


def request_object():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None
    return payload


def user_json(user):
    return {"id": user["id"], "email": user["email"], "created_at": user["created_at"]}


def job_json(job):
    return {
        "id": job["id"],
        "company": job["company"],
        "title": job["title"],
        "location": job["location"],
        "url": job["url"],
        "status": job["status"],
        "notes": job["notes"],
        "applied_on": job["applied_on"],
        "created_at": job["created_at"],
        "updated_at": job["updated_at"],
    }


@api_bp.get("/health")
def health_check():
    get_db().execute("SELECT 1").fetchone()
    return jsonify(status="ok", service="jobpilot-api", version="v1", database="ok")


@api_bp.post("/auth/register")
def register():
    payload = request_object()
    if payload is None:
        return error_response("invalid_json", "A JSON object is required", 400)
    if set(payload) != {"email", "password"}:
        return error_response(
            "invalid_fields", "Only email and password are accepted", 400
        )

    email = validate_email(payload.get("email"))
    password, password_error = validate_password(payload.get("password"))
    if email is None:
        return error_response("invalid_email", "Enter a valid email address", 400)
    if password_error:
        return error_response("invalid_password", password_error, 400)

    db = get_db()
    user_id, created_at = new_id(), now()
    try:
        db.execute(
            "INSERT INTO users (id, email, password_hash, created_at) "
            "VALUES (?, ?, ?, ?)",
            (user_id, email, generate_password_hash(password), created_at),
        )
        db.commit()
    except sqlite3.IntegrityError as error:
        db.rollback()
        if "UNIQUE constraint failed: users.email" in str(error):
            return error_response(
                "email_in_use", "An account with this email already exists", 409
            )
        raise

    token, expires_at = issue_token(user_id)
    user = db.execute(
        "SELECT id, email, created_at FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    return jsonify(token=token, expires_at=expires_at, user=user_json(user)), 201


@api_bp.post("/auth/login")
def login():
    payload = request_object()
    if payload is None:
        return error_response("invalid_json", "A JSON object is required", 400)
    if set(payload) != {"email", "password"}:
        return error_response(
            "invalid_fields", "Only email and password are accepted", 400
        )
    email = validate_email(payload.get("email"))
    password = payload.get("password")
    if email is None or not isinstance(password, str):
        return error_response(
            "invalid_credentials", "Email or password is incorrect", 401
        )

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        return error_response(
            "invalid_credentials", "Email or password is incorrect", 401
        )

    token, expires_at = issue_token(user["id"])
    return jsonify(token=token, expires_at=expires_at, user=user_json(user))


@api_bp.post("/auth/logout")
@require_authentication
def logout():
    get_db().execute("DELETE FROM access_tokens WHERE token_hash = ?", (g.token_hash,))
    get_db().commit()
    return "", 204


@api_bp.get("/auth/me")
@require_authentication
def current_user():
    user = get_db().execute(
        "SELECT id, email, created_at FROM users WHERE id = ?", (g.user_id,)
    ).fetchone()
    return jsonify(user=user_json(user))


@api_bp.get("/jobs")
@require_authentication
def list_jobs():
    status = request.args.get("status")
    if status is not None and (
        not isinstance(status, str) or status not in JOB_STATUSES
    ):
        return error_response("invalid_status", "Unknown job application status", 400)
    try:
        limit = int(request.args.get("limit", "20"))
        offset = int(request.args.get("offset", "0"))
    except ValueError:
        return error_response(
            "invalid_pagination", "limit and offset must be integers", 400
        )
    if not 1 <= limit <= 100 or offset < 0:
        return error_response(
            "invalid_pagination",
            "limit must be 1-100 and offset cannot be negative",
            400,
        )

    db = get_db()
    where = "user_id = ?"
    parameters = [g.user_id]
    if status is not None:
        where += " AND status = ?"
        parameters.append(status)
    total = db.execute(
        f"SELECT COUNT(*) FROM job_applications WHERE {where}", parameters
    ).fetchone()[0]
    rows = db.execute(
        f"SELECT * FROM job_applications WHERE {where} "
        "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        [*parameters, limit, offset],
    ).fetchall()
    return jsonify(
        items=[job_json(row) for row in rows],
        pagination={"limit": limit, "offset": offset, "total": total},
    )


@api_bp.post("/jobs")
@require_authentication
def create_job():
    payload = request_object()
    if payload is None:
        return error_response("invalid_json", "A JSON object is required", 400)
    job, errors = parse_job_payload(payload)
    if errors:
        return error_response("invalid_job", "; ".join(errors), 400)

    job_id, timestamp = new_id(), now()
    db = get_db()
    db.execute(
        """INSERT INTO job_applications
        (
            id, user_id, company, title, location, url, status, notes, applied_on,
            created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            job_id,
            g.user_id,
            job["company"],
            job["title"],
            job["location"],
            job["url"],
            job["status"],
            job["notes"],
            job["applied_on"],
            timestamp,
            timestamp,
        ),
    )
    db.commit()
    row = db.execute(
        "SELECT * FROM job_applications WHERE id = ?", (job_id,)
    ).fetchone()
    return jsonify(job=job_json(row)), 201


@api_bp.get("/jobs/<job_id>")
@require_authentication
def get_job(job_id):
    row = get_db().execute(
        "SELECT * FROM job_applications WHERE id = ? AND user_id = ?",
        (job_id, g.user_id),
    ).fetchone()
    if row is None:
        return error_response("not_found", "Job application not found", 404)
    return jsonify(job=job_json(row))


@api_bp.patch("/jobs/<job_id>")
@require_authentication
def update_job(job_id):
    payload = request_object()
    if payload is None:
        return error_response("invalid_json", "A JSON object is required", 400)
    unknown_fields = set(payload) - JOB_FIELDS
    if unknown_fields:
        return error_response(
            "unknown_fields", "Request contains unsupported fields", 400
        )
    if not payload:
        return error_response(
            "empty_update", "Provide at least one field to update", 400
        )

    db = get_db()
    existing = db.execute(
        "SELECT * FROM job_applications WHERE id = ? AND user_id = ?",
        (job_id, g.user_id),
    ).fetchone()
    if existing is None:
        return error_response("not_found", "Job application not found", 404)
    merged = {field: existing[field] for field in JOB_FIELDS}
    merged.update(payload)
    job, errors = parse_job_payload(merged)
    if errors:
        return error_response("invalid_job", "; ".join(errors), 400)

    timestamp = now()
    db.execute(
        """UPDATE job_applications SET company = ?, title = ?, location = ?, url = ?,
        status = ?, notes = ?, applied_on = ?, updated_at = ?
        WHERE id = ? AND user_id = ?""",
        (
            job["company"],
            job["title"],
            job["location"],
            job["url"],
            job["status"],
            job["notes"],
            job["applied_on"],
            timestamp,
            job_id,
            g.user_id,
        ),
    )
    db.commit()
    row = db.execute(
        "SELECT * FROM job_applications WHERE id = ?", (job_id,)
    ).fetchone()
    return jsonify(job=job_json(row))


@api_bp.delete("/jobs/<job_id>")
@require_authentication
def delete_job(job_id):
    cursor = get_db().execute(
        "DELETE FROM job_applications WHERE id = ? AND user_id = ?", (job_id, g.user_id)
    )
    get_db().commit()
    if cursor.rowcount == 0:
        return error_response("not_found", "Job application not found", 404)
    return "", 204
