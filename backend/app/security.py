from datetime import datetime, timedelta, timezone
from functools import wraps
import hashlib
import secrets
import uuid

from flask import g, jsonify, request

from backend.app.database import db
from backend.app.models import AccessToken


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
    db.session.query(AccessToken).filter(
        AccessToken.expires_at <= created_at
    ).delete(synchronize_session=False)
    db.session.add(
        AccessToken(
            token_hash=token_hash,
            user_id=user_id,
            expires_at=expires_at,
            created_at=created_at,
        )
    )
    db.session.commit()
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
        record = db.session.get(AccessToken, token_hash)
        if record is None or record.expires_at <= now():
            return jsonify(
                error={
                    "code": "invalid_token",
                    "message": "Token is invalid or expired",
                }
            ), 401

        g.user_id = record.user_id
        g.token_hash = token_hash
        return view(*args, **kwargs)

    return wrapped
