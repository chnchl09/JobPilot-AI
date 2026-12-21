from pathlib import Path

from sqlalchemy import inspect

import pytest
from flask import jsonify, request

from backend.app import create_app, database_uri
from backend.app.database import db


def test_postgres_url_uses_psycopg_driver(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://candidate:unused@example.invalid/jobpilot"
    )

    assert database_uri("unused") == (
        "postgresql+psycopg://candidate:unused@example.invalid/jobpilot"
    )


def test_existing_psycopg_url_is_preserved(monkeypatch):
    configured_url = "postgresql+psycopg://candidate:unused@example.invalid/jobpilot"
    monkeypatch.setenv("DATABASE_URL", configured_url)

    assert database_uri("unused") == configured_url


def test_production_rejects_sqlite_database():
    with pytest.raises(RuntimeError, match="Production requires DATABASE_URL"):
        create_app(
            {
                "APP_ENV": "production",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            }
        )


def test_production_requires_tls_redis_for_rate_limits():
    with pytest.raises(RuntimeError, match="TLS-enabled Redis"):
        create_app(
            {
                "APP_ENV": "production",
                "SQLALCHEMY_DATABASE_URI": (
                    "postgresql+psycopg://candidate:unused@example.invalid/jobpilot"
                ),
                "RATELIMIT_STORAGE_URI": "memory://",
            }
        )


def test_production_requires_an_absolute_resume_storage_path():
    with pytest.raises(RuntimeError, match="absolute RESUME_STORAGE_DIR"):
        create_app(
            {
                "APP_ENV": "production",
                "SQLALCHEMY_DATABASE_URI": (
                    "postgresql+psycopg://candidate:unused@example.invalid/jobpilot"
                ),
                "RATELIMIT_STORAGE_URI": "rediss://cache.example.invalid:6379/0",
                "RESUME_STORAGE_DIR": "relative/resumes",
            }
        )


def test_application_rejects_unknown_environment_name():
    with pytest.raises(RuntimeError, match="APP_ENV must be"):
        create_app({"APP_ENV": "prod"})


def test_empty_resume_storage_setting_uses_private_instance_directory(monkeypatch):
    monkeypatch.setenv("RESUME_STORAGE_DIR", "")

    app = create_app()

    assert app.config["RESUME_STORAGE_DIR"].endswith("resumes")
    assert Path(app.config["RESUME_STORAGE_DIR"]).is_absolute()
    with app.app_context():
        db.engine.dispose()


def test_configured_trusted_proxy_sets_client_ip(monkeypatch, tmp_path):
    database_path = (tmp_path / "proxy-test.sqlite3").as_posix()
    app = create_app(
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_path}",
            "TRUSTED_PROXY_COUNT": 1,
        }
    )
    app.config["TESTING"] = True
    app.add_url_rule(
        "/test-client-ip",
        view_func=lambda: jsonify(remote_addr=request.remote_addr),
    )

    response = app.test_client().get(
        "/test-client-ip", headers={"X-Forwarded-For": "203.0.113.10"}
    )

    assert response.get_json()["remote_addr"] == "203.0.113.10"
    with app.app_context():
        db.engine.dispose()


def test_invalid_trusted_proxy_count_is_rejected():
    with pytest.raises(RuntimeError, match="TRUSTED_PROXY_COUNT must be an integer"):
        create_app({"TRUSTED_PROXY_COUNT": "many"})


def test_migration_command_creates_a_fresh_database(tmp_path):
    database_path = (tmp_path / "migration-test.sqlite3").as_posix()
    app = create_app(
        {
            "APP_ENV": "testing",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_path}",
        }
    )
    result = app.test_cli_runner().invoke(args=["db", "upgrade"])
    consistency = app.test_cli_runner().invoke(args=["db", "check"])

    assert result.exit_code == 0, result.output
    assert consistency.exit_code == 0, consistency.output
    with app.app_context():
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "users", "access_tokens", "job_applications", "candidate_profiles",
            "candidate_resumes", "alembic_version",
        } <= tables
        db.engine.dispose()
