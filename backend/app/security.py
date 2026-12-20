from datetime import datetime, timedelta, timezone
from functools import wraps
import hashlib
import secrets
import uuid

from flask import g, jsonify, request

from backend.app.database import get_db


TOKEN_LIFETIME = timedelta(hours=12)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id():
    return uuid.uuid4().hex


def issue_token(user_id):
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    created_at = now()
    expires_at = (datetime.now(timezone.utc) + TOKEN_LIFETIME).isoformat(
        timespec="seconds"
    )
    db = get_db()
    db.execute("DELETE FROM access_tokens WHERE expires_at <= ?", (created_at,))
    db.execute(
        "INSERT INTO access_tokens "
        "(token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token_hash, user_id, expires_at, created_at),
    )
    db.commit()
    return token, expires_at


def require_authentication(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        authorization = request.headers.get("Authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return jsonify(
                error={
                    "code": "authentication_required",
                    "message": "Provide a bearer token",
                }
            ), 401

        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        record = get_db().execute(
            "SELECT user_id, expires_at FROM access_tokens WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if record is None or record["expires_at"] <= now():
            return jsonify(
                error={
                    "code": "invalid_token",
                    "message": "Token is invalid or expired",
                }
            ), 401

        g.user_id = record["user_id"]
        g.token_hash = token_hash
        return view(*args, **kwargs)

    return wrapped
