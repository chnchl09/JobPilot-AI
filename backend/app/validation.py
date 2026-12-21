from datetime import date
import re
from urllib.parse import urlsplit


JOB_FIELDS = {"company", "title", "location", "url", "status", "notes", "applied_on"}
JOB_STATUSES = {"saved", "applied", "interviewing", "offer", "rejected", "withdrawn"}
PROFILE_FIELDS = {
    "first_name", "last_name", "headline", "role_track", "target_roles",
    "location", "work_mode", "years_experience", "skills",
    "teaching_subjects", "preferred_locations", "bio",
}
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


def parse_profile_payload(payload):
    errors = []
    if set(payload) - PROFILE_FIELDS:
        errors.append("Request contains unsupported profile fields")
    profile = {}
    string_limits = {
        "first_name": 80, "last_name": 80, "headline": 160,
        "location": 160, "bio": 2000,
    }
    for field, limit in string_limits.items():
        value = payload.get(field, "")
        if not isinstance(value, str):
            errors.append(f"{field} must be a string")
            profile[field] = ""
        elif len(value.strip()) > limit:
            errors.append(f"{field} must be no more than {limit} characters")
            profile[field] = value.strip()
        else:
            profile[field] = value.strip()

    role_track = payload.get("role_track", "it")
    if not isinstance(role_track, str) or role_track not in {"it", "teaching", "both"}:
        errors.append("role_track must be it, teaching, or both")
    profile["role_track"] = role_track

    work_mode = payload.get("work_mode", "any")
    valid_work_modes = {"any", "remote", "hybrid", "onsite"}
    if not isinstance(work_mode, str) or work_mode not in valid_work_modes:
        errors.append("work_mode must be any, remote, hybrid, or onsite")
    profile["work_mode"] = work_mode

    years = payload.get("years_experience", 0)
    if isinstance(years, bool) or not isinstance(years, int) or not 0 <= years <= 60:
        errors.append("years_experience must be an integer from 0 to 60")
        years = 0
    profile["years_experience"] = years

    list_rules = {
        "target_roles": (20, 80), "skills": (50, 80),
        "teaching_subjects": (30, 80), "preferred_locations": (10, 160),
    }
    for field, (max_items, item_limit) in list_rules.items():
        values = payload.get(field, [])
        if not isinstance(values, list) or len(values) > max_items:
            errors.append(f"{field} must be a list with no more than {max_items} items")
            profile[field] = []
            continue
        clean_values = []
        seen = set()
        for item in values:
            invalid_item = (
                not isinstance(item, str)
                or not item.strip()
                or len(item.strip()) > item_limit
            )
            if invalid_item:
                errors.append(
                    f"Each {field} item must be a non-empty string of at most "
                    f"{item_limit} characters"
                )
                continue
            normalized = item.strip()
            if normalized.casefold() not in seen:
                clean_values.append(normalized)
                seen.add(normalized.casefold())
        profile[field] = clean_values
    return profile, errors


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
        elif len(url.strip()) > 2048:
            errors.append("url must be no more than 2048 characters")
            job["url"] = url.strip()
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
