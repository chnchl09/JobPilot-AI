from datetime import date
import re
from urllib.parse import urlsplit


JOB_FIELDS = {"company", "title", "location", "url", "status", "notes", "applied_on"}
JOB_STATUSES = {"saved", "applied", "interviewing", "offer", "rejected", "withdrawn"}
EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+\Z")
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


def validate_email(value):
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
        return None
    return email


def validate_password(value):
    if not isinstance(value, str):
        return None, "Password is required"
    if len(value) < 12:
        return None, "Password must be at least 12 characters"
    if len(value) > 128:
        return None, "Password must be no more than 128 characters"
    return value, None


def parse_job_payload(payload):
    errors = []
    if set(payload) - JOB_FIELDS:
        errors.append("Request contains unsupported fields")
    job = {}
    for field in ("company", "title"):
        value = payload.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{field} is required")
            job[field] = ""
        elif len(value.strip()) > 200:
            errors.append(f"{field} must be no more than 200 characters")
            job[field] = value.strip()
        else:
            job[field] = value.strip()

    job["status"] = payload.get("status", "saved")
    if not isinstance(job["status"], str) or job["status"] not in JOB_STATUSES:
        errors.append(
            "status must be saved, applied, interviewing, offer, rejected, or withdrawn"
        )

    for field, max_length in (("location", 200), ("notes", 10000)):
        value = payload.get(field)
        if value is not None and not isinstance(value, str):
            errors.append(f"{field} must be a string or null")
        elif value is not None and len(value) > max_length:
            errors.append(f"{field} must be no more than {max_length} characters")
        job[field] = value.strip() if isinstance(value, str) else None

    url = payload.get("url")
    if url is not None:
        if not isinstance(url, str):
            errors.append("url must be a string or null")
        else:
            try:
                parsed_url = urlsplit(url.strip())
                valid_url = (
                    parsed_url.scheme in {"http", "https"} and bool(parsed_url.netloc)
                )
            except ValueError:
                valid_url = False
            if not valid_url:
                errors.append("url must be a valid HTTP or HTTPS URL")
            job["url"] = url.strip()
    else:
        job["url"] = None

    applied_on = payload.get("applied_on")
    if applied_on is not None:
        if not isinstance(applied_on, str):
            errors.append("applied_on must be a date in YYYY-MM-DD format or null")
        else:
            try:
                if not DATE_PATTERN.fullmatch(applied_on):
                    raise ValueError
                job["applied_on"] = date.fromisoformat(applied_on).isoformat()
            except ValueError:
                errors.append("applied_on must be a date in YYYY-MM-DD format")
                job["applied_on"] = None
    else:
        job["applied_on"] = None
    return job, errors
