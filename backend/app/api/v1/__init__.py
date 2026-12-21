import hashlib
import os
from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, request, send_file
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from backend.app.database import db
from backend.app.ai_service import AIServiceError, ai_workflow, build_prompt
from backend.app.models import (
    AccessToken,
    CandidateProfile,
    CandidateResume,
    JobApplication,
    User,
)
from backend.app.matching import match_profile_to_description
from backend.app.job_discovery import JobDiscoveryService
from backend.app.job_providers import (
    JobProviderError,
    JobProviderNotConfigured,
    JobProviderRateLimited,
    JobProviderUnauthorized,
    JobSearchQuery,
    UnsupportedJobFilter,
)
from backend.app.rate_limit import limiter
from backend.app.resume_service import (
    MAX_RESUME_BYTES,
    MIME_TYPES,
    ResumeValidationError,
    extract_resume_text,
    new_storage_name,
    resume_file_path,
    safe_filename,
    write_resume_file,
)
from backend.app.security import issue_token, new_id, now, require_authentication
from backend.app.validation import (
    JOB_STATUSES,
    parse_job_payload,
    parse_profile_payload,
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
    return {"id": user.id, "email": user.email, "created_at": user.created_at}


def job_json(job):
    return {
        "id": job.id,
        "company": job.company,
        "title": job.title,
        "location": job.location,
        "url": job.url,
        "status": job.status,
        "notes": job.notes,
        "applied_on": job.applied_on,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
    }


PROFILE_DEFAULTS = {
    "first_name": "", "last_name": "", "headline": "", "role_track": "it",
    "target_roles": [], "location": "", "work_mode": "any",
    "years_experience": 0, "skills": [], "teaching_subjects": [],
    "preferred_locations": [], "bio": "",
}
AI_TASKS = {
    "resume_analysis", "job_description_analysis", "resume_optimization",
    "cover_letter", "recruiter_message",
}


def profile_json(profile):
    data = dict(PROFILE_DEFAULTS)
    if profile is not None:
        for field in PROFILE_DEFAULTS:
            data[field] = getattr(profile, field)
        data["created_at"] = profile.created_at
        data["updated_at"] = profile.updated_at
    else:
        data["created_at"] = None
        data["updated_at"] = None
    return data


def resume_json(resume):
    return {
        "id": resume.id,
        "filename": resume.original_filename,
        "media_type": resume.media_type,
        "file_size": resume.file_size,
        "parse_status": resume.parse_status,
        "created_at": resume.created_at,
    }


@api_bp.get("/health")
def health_check():
    db.session.execute(select(1)).scalar_one()
    return jsonify(status="ok", service="jobpilot-api", version="v1", database="ok")


@api_bp.post("/auth/register")
@limiter.limit("3 per minute")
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

    user_id, created_at = new_id(), now()
    try:
        db.session.add(
            User(
                id=user_id,
                email=email,
                password_hash=generate_password_hash(password),
                created_at=created_at,
            )
        )
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        constraint_name = getattr(
            getattr(error.orig, "diag", None), "constraint_name", None
        )
        if "users.email" in str(error.orig) or constraint_name == "users_email_key":
            return error_response(
                "email_in_use", "An account with this email already exists", 409
            )
        raise

    token, expires_at = issue_token(user_id)
    user = db.session.get(User, user_id)
    return jsonify(token=token, expires_at=expires_at, user=user_json(user)), 201


@api_bp.post("/auth/login")
@limiter.limit("5 per minute")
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

    user = db.session.scalar(select(User).where(User.email == email))
    if user is None or not check_password_hash(user.password_hash, password):
        return error_response(
            "invalid_credentials", "Email or password is incorrect", 401
        )

    token, expires_at = issue_token(user.id)
    return jsonify(token=token, expires_at=expires_at, user=user_json(user))


@api_bp.post("/auth/logout")
@require_authentication
def logout():
    token = db.session.get(AccessToken, g.token_hash)
    db.session.delete(token)
    db.session.commit()
    return "", 204


@api_bp.get("/auth/me")
@require_authentication
def current_user():
    user = db.session.get(User, g.user_id)
    return jsonify(user=user_json(user))


@api_bp.get("/profile")
@require_authentication
def get_profile():
    profile = db.session.get(CandidateProfile, g.user_id)
    return jsonify(profile=profile_json(profile))


@api_bp.put("/profile")
@require_authentication
def save_profile():
    payload = request_object()
    if payload is None:
        return error_response("invalid_json", "A JSON object is required", 400)
    existing = db.session.get(CandidateProfile, g.user_id)
    merged = profile_json(existing)
    merged.pop("created_at")
    merged.pop("updated_at")
    merged.update(payload)
    profile_data, errors = parse_profile_payload(merged)
    if errors:
        return error_response("invalid_profile", "; ".join(errors), 400)

    timestamp = now()
    if existing is None:
        existing = CandidateProfile(
            user_id=g.user_id, created_at=timestamp, updated_at=timestamp
        )
        db.session.add(existing)
    for field, value in profile_data.items():
        setattr(existing, field, value)
    existing.updated_at = timestamp
    db.session.commit()
    return jsonify(profile=profile_json(existing))


@api_bp.get("/resumes")
@require_authentication
def list_resumes():
    rows = db.session.scalars(
        select(CandidateResume)
        .where(CandidateResume.user_id == g.user_id)
        .order_by(CandidateResume.created_at.desc(), CandidateResume.id.desc())
    ).all()
    return jsonify(items=[resume_json(row) for row in rows])


@api_bp.post("/resumes")
@require_authentication
@limiter.limit("10 per hour")
def upload_resume():
    uploaded = request.files.get("file")
    if uploaded is None:
        return error_response("missing_file", "Choose a resume file to upload", 400)
    try:
        filename, extension = safe_filename(uploaded.filename)
        raw = uploaded.stream.read(MAX_RESUME_BYTES + 1)
        if not raw:
            raise ResumeValidationError("The selected file is empty")
        if len(raw) > MAX_RESUME_BYTES:
            raise ResumeValidationError("Resume files must be 5 MiB or smaller")
        text, parse_status = extract_resume_text(raw, extension)
    except ResumeValidationError as error:
        return error_response("invalid_resume", str(error), 400)

    storage_name = new_storage_name(extension)
    storage_directory = current_app.config["RESUME_STORAGE_DIR"]
    try:
        stored_path = write_resume_file(storage_directory, storage_name, raw)
        row = CandidateResume(
            id=new_id(),
            user_id=g.user_id,
            original_filename=filename,
            media_type=MIME_TYPES[extension],
            file_size=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            storage_name=storage_name,
            parse_status=parse_status,
            extracted_text=text,
            created_at=now(),
        )
        db.session.add(row)
        db.session.commit()
    except Exception:
        db.session.rollback()
        if "stored_path" in locals():
            Path(stored_path).unlink(missing_ok=True)
        current_app.logger.exception("Resume upload failed for account %s", g.user_id)
        return error_response(
            "resume_upload_failed", "The resume could not be saved", 500
        )
    return jsonify(resume=resume_json(row)), 201


def owned_resume(resume_id):
    return db.session.scalar(
        select(CandidateResume).where(
            CandidateResume.id == resume_id, CandidateResume.user_id == g.user_id
        )
    )


@api_bp.get("/resumes/<resume_id>")
@require_authentication
def get_resume(resume_id):
    row = owned_resume(resume_id)
    if row is None:
        return error_response("not_found", "Resume not found", 404)
    return jsonify(resume=resume_json(row))


@api_bp.get("/resumes/<resume_id>/text")
@require_authentication
def get_resume_text(resume_id):
    row = owned_resume(resume_id)
    if row is None:
        return error_response("not_found", "Resume not found", 404)
    return jsonify(text=row.extracted_text, parse_status=row.parse_status)


@api_bp.get("/resumes/<resume_id>/file")
@require_authentication
def download_resume(resume_id):
    row = owned_resume(resume_id)
    if row is None:
        return error_response("not_found", "Resume not found", 404)
    try:
        path = resume_file_path(
            current_app.config["RESUME_STORAGE_DIR"], row.storage_name
        )
    except ResumeValidationError:
        return error_response(
            "resume_storage_error", "Resume storage key is invalid", 500
        )
    if not path.is_file():
        return error_response(
            "resume_file_missing", "The stored resume is unavailable", 404
        )
    response = send_file(
        path,
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=row.original_filename,
        conditional=False,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@api_bp.delete("/resumes/<resume_id>")
@require_authentication
def delete_resume(resume_id):
    row = owned_resume(resume_id)
    if row is None:
        return error_response("not_found", "Resume not found", 404)
    storage_name = row.storage_name
    db.session.delete(row)
    db.session.commit()
    try:
        path = resume_file_path(
            current_app.config["RESUME_STORAGE_DIR"], storage_name
        )
        path.unlink(missing_ok=True)
    except (OSError, ResumeValidationError):
        current_app.logger.exception(
            "Resume file cleanup failed for account %s", g.user_id
        )
    return "", 204


@api_bp.post("/matches/score")
@require_authentication
@limiter.limit("20 per minute")
def score_job_match():
    payload = request_object()
    if payload is None:
        return error_response("invalid_json", "A JSON object is required", 400)
    if set(payload) != {"job_description"}:
        return error_response(
            "invalid_fields", "Only job_description is accepted", 400
        )
    description = payload.get("job_description")
    if not isinstance(description, str) or not description.strip():
        return error_response(
            "invalid_job_description", "A job description is required", 400
        )
    if len(description) > 20_000:
        return error_response(
            "invalid_job_description",
            "Job description must be no more than 20,000 characters",
            400,
        )
    profile = db.session.get(CandidateProfile, g.user_id)
    if profile is None:
        return error_response(
            "profile_required", "Save your candidate profile before matching", 400
        )
    try:
        result = match_profile_to_description(profile, description)
    except ValueError as error:
        return error_response("profile_evidence_required", str(error), 400)
    return jsonify(match=result)


@api_bp.get("/discovery/providers")
@require_authentication
def discovery_providers():
    service = current_app.extensions["job_discovery"]
    return jsonify(providers=service.provider_capabilities())


@api_bp.get("/discovery/search")
@require_authentication
@limiter.limit("75 per day", key_func=lambda: "job-discovery-shared-provider-quota")
def discover_jobs():
    allowed_parameters = {
        "keyword", "location", "page", "per_page", "category",
        "experience_level", "work_mode",
    }
    if set(request.args) - allowed_parameters:
        return error_response("invalid_parameters", "Unsupported search parameters", 400)
    keyword = request.args.get("keyword", "").strip()
    location = request.args.get("location", "").strip()
    if not keyword or len(keyword) > 120:
        return error_response(
            "invalid_keyword", "keyword is required and must be at most 120 characters", 400
        )
    if not location or len(location) > 120:
        return error_response(
            "invalid_location", "location is required and must be at most 120 characters", 400
        )
    try:
        page = int(request.args.get("page", "1"))
        per_page = int(request.args.get("per_page", "20"))
    except ValueError:
        return error_response("invalid_pagination", "page and per_page must be integers", 400)
    if not 1 <= page <= 1_000 or not 1 <= per_page <= 50:
        return error_response(
            "invalid_pagination", "page must be 1-1000 and per_page must be 1-50", 400
        )

    category = request.args.get("category") or None
    if category is not None and category not in {"it", "teaching"}:
        return error_response("invalid_category", "category must be it or teaching", 400)
    experience_level = request.args.get("experience_level") or None
    if experience_level is not None and experience_level not in {"entry", "mid", "senior"}:
        return error_response(
            "invalid_experience_level", "experience_level must be entry, mid, or senior", 400
        )
    work_mode = request.args.get("work_mode") or None
    if work_mode is not None and work_mode not in {"remote", "hybrid", "onsite"}:
        return error_response(
            "invalid_work_mode", "work_mode must be remote, hybrid, or onsite", 400
        )
    query = JobSearchQuery(
        keyword=keyword,
        location=location,
        page=page,
        per_page=per_page,
        category=category,
        experience_level=experience_level,
        work_mode=work_mode,
    )
    service: JobDiscoveryService = current_app.extensions["job_discovery"]
    try:
        result = service.search(query)
    except JobProviderNotConfigured:
        return error_response(
            "provider_unavailable", "No authorized job provider is configured", 503
        )
    except UnsupportedJobFilter as error:
        return error_response("unsupported_filter", str(error), 422)
    except JobProviderUnauthorized:
        current_app.logger.error("Configured job provider rejected its credentials")
        return error_response("provider_authentication_failed", "Job provider access failed", 502)
    except JobProviderRateLimited:
        return error_response("provider_rate_limited", "Job provider quota was reached", 503)
    except JobProviderError:
        current_app.logger.warning("One or more configured job providers failed")
        return error_response("provider_error", "Job search is temporarily unavailable", 502)

    return jsonify(
        items=[job.to_dict() for job in result.items],
        pagination={
            "page": result.page,
            "per_page": result.per_page,
            "total": result.total,
            "has_more": result.has_more,
        },
        providers=result.providers,
        duplicate_count=result.duplicate_count,
        warnings=result.warnings,
    )


@api_bp.get("/ai/status")
@require_authentication
def ai_status():
    return jsonify(
        configured=bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        model=os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"),
    )


@api_bp.post("/ai/assist")
@require_authentication
@limiter.limit("5 per minute")
def ai_assist():
    payload = request_object()
    if payload is None:
        return error_response("invalid_json", "A JSON object is required", 400)
    allowed = {"task", "resume_id", "job_description", "consent"}
    if set(payload) - allowed:
        return error_response("invalid_fields", "Unsupported AI request fields", 400)
    task = payload.get("task")
    if not isinstance(task, str) or task not in AI_TASKS:
        return error_response("invalid_task", "Choose a supported AI task", 400)
    if payload.get("consent") is not True:
        return error_response(
            "consent_required",
            "Confirm that you consent to sending this content to Gemini",
            400,
        )
    job_description = payload.get("job_description", "")
    if not isinstance(job_description, str) or len(job_description) > 20_000:
        return error_response(
            "invalid_job_description", "Job description must be text under 20,000 characters", 400
        )
    resume_text = ""
    if task != "job_description_analysis":
        resume_id = payload.get("resume_id")
        if not isinstance(resume_id, str):
            return error_response("resume_required", "Choose one of your resumes", 400)
        resume = owned_resume(resume_id)
        if resume is None:
            return error_response("not_found", "Resume not found", 404)
        if not resume.extracted_text:
            return error_response(
                "resume_has_no_text", "This resume has no text to send for analysis", 400
            )
        resume_text = resume.extracted_text
    if task in {
        "job_description_analysis", "resume_optimization", "cover_letter",
        "recruiter_message",
    } and not job_description.strip():
        return error_response(
            "job_description_required", "Provide the job description for this task", 400
        )
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        return error_response(
            "ai_not_configured", "Gemini is not configured on this server", 503
        )

    profile = None
    if task in {"resume_optimization", "cover_letter", "recruiter_message"}:
        profile = db.session.get(CandidateProfile, g.user_id)
    prompt = build_prompt(
        task,
        resume_text=resume_text,
        job_description=job_description,
        profile=profile_json(profile) if profile is not None else None,
    )
    try:
        output = ai_workflow.invoke(prompt)
    except AIServiceError:
        current_app.logger.warning("Gemini workflow failed for account %s", g.user_id)
        return error_response(
            "ai_unavailable", "AI assistance is temporarily unavailable", 503
        )
    return jsonify(task=task, output=output, requires_user_review=True)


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

    statement = select(JobApplication).where(JobApplication.user_id == g.user_id)
    count_statement = select(func.count()).select_from(JobApplication).where(
        JobApplication.user_id == g.user_id
    )
    if status is not None:
        statement = statement.where(JobApplication.status == status)
        count_statement = count_statement.where(JobApplication.status == status)
    total = db.session.scalar(count_statement)
    rows = db.session.scalars(
        statement.order_by(JobApplication.created_at.desc(), JobApplication.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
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
    row = JobApplication(
        id=job_id,
        user_id=g.user_id,
        company=job["company"],
        title=job["title"],
        location=job["location"],
        url=job["url"],
        status=job["status"],
        notes=job["notes"],
        applied_on=job["applied_on"],
        created_at=timestamp,
        updated_at=timestamp,
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(job=job_json(row)), 201


@api_bp.get("/jobs/<job_id>")
@require_authentication
def get_job(job_id):
    row = db.session.scalar(
        select(JobApplication).where(
            JobApplication.id == job_id, JobApplication.user_id == g.user_id
        )
    )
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

    existing = db.session.scalar(
        select(JobApplication).where(
            JobApplication.id == job_id, JobApplication.user_id == g.user_id
        )
    )
    if existing is None:
        return error_response("not_found", "Job application not found", 404)
    merged = {field: getattr(existing, field) for field in JOB_FIELDS}
    merged.update(payload)
    job, errors = parse_job_payload(merged)
    if errors:
        return error_response("invalid_job", "; ".join(errors), 400)

    timestamp = now()
    for field, value in job.items():
        setattr(existing, field, value)
    existing.updated_at = timestamp
    db.session.commit()
    return jsonify(job=job_json(existing))


@api_bp.delete("/jobs/<job_id>")
@require_authentication
def delete_job(job_id):
    row = db.session.scalar(
        select(JobApplication).where(
            JobApplication.id == job_id, JobApplication.user_id == g.user_id
        )
    )
    if row is None:
        return error_response("not_found", "Job application not found", 404)
    db.session.delete(row)
    db.session.commit()
    return "", 204
