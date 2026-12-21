import os

import backend.app as app_module
from backend.app import create_app
from backend.app.database import db


def _create_test_app(tmp_path):
    app = create_app(
        {
            "APP_ENV": "testing",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "RESUME_STORAGE_DIR": str(tmp_path / "resumes"),
        }
    )
    return app


def _clear_jobpilot_environment(monkeypatch):
    for name in (
        "APP_ENV",
        "ADZUNA_APP_ID",
        "ADZUNA_APP_KEY",
        "ADZUNA_LISTINGS_ENABLED",
    ):
        monkeypatch.delenv(name, raising=False)


def _dispose_test_app(app):
    try:
        with app.app_context():
            db.engine.dispose()
    finally:
        # dotenv writes to os.environ outside pytest's monkeypatch tracking.
        for name in (
            "APP_ENV",
            "ADZUNA_APP_ID",
            "ADZUNA_APP_KEY",
            "ADZUNA_LISTINGS_ENABLED",
        ):
            os.environ.pop(name, None)


def test_missing_adzuna_environment_leaves_provider_unconfigured(
    monkeypatch, tmp_path
):
    _clear_jobpilot_environment(monkeypatch)
    monkeypatch.setattr(app_module, "DOTENV_PATH", tmp_path / "missing.env")

    app = _create_test_app(tmp_path)
    try:
        assert app.extensions["job_discovery"].providers == []
    finally:
        _dispose_test_app(app)


def test_project_dotenv_is_loaded_independent_of_working_directory(
    monkeypatch, tmp_path
):
    _clear_jobpilot_environment(monkeypatch)
    dotenv_path = tmp_path / "project" / ".env"
    dotenv_path.parent.mkdir()
    dotenv_path.write_text(
        "APP_ENV=testing\n"
        "ADZUNA_LISTINGS_ENABLED=true\n"
        "ADZUNA_APP_ID=adzuna-dummy-test-id\n"
        "ADZUNA_APP_KEY=adzuna-dummy-test-key\n",
        encoding="utf-8",
    )
    other_directory = tmp_path / "another-working-directory"
    other_directory.mkdir()
    monkeypatch.chdir(other_directory)
    monkeypatch.setattr(app_module, "DOTENV_PATH", dotenv_path)

    app = _create_test_app(tmp_path)
    try:
        providers = app.extensions["job_discovery"].providers
        assert len(providers) == 1
        assert providers[0].name == "Adzuna"
        assert providers[0].country_code == "in"
    finally:
        _dispose_test_app(app)


def test_process_environment_takes_precedence_over_dotenv(monkeypatch, tmp_path):
    _clear_jobpilot_environment(monkeypatch)
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text(
        "APP_ENV=testing\n"
        "ADZUNA_LISTINGS_ENABLED=true\n"
        "ADZUNA_APP_ID=adzuna-dummy-file-id\n"
        "ADZUNA_APP_KEY=adzuna-dummy-file-key\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ADZUNA_APP_ID", "adzuna-dummy-process-id")
    monkeypatch.setattr(app_module, "DOTENV_PATH", dotenv_path)

    app = _create_test_app(tmp_path)
    try:
        providers = app.extensions["job_discovery"].providers
        assert len(providers) == 1
        assert providers[0].app_id == "adzuna-dummy-process-id"
    finally:
        _dispose_test_app(app)


def test_production_environment_does_not_load_dotenv(monkeypatch, tmp_path):
    _clear_jobpilot_environment(monkeypatch)
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text(
        "ADZUNA_LISTINGS_ENABLED=true\n"
        "ADZUNA_APP_ID=adzuna-dummy-test-id\n"
        "ADZUNA_APP_KEY=adzuna-dummy-test-key\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(app_module, "DOTENV_PATH", dotenv_path)
    monkeypatch.setenv("APP_ENV", "production")

    app_module.load_local_environment()

    assert "ADZUNA_LISTINGS_ENABLED" not in os.environ
    assert "ADZUNA_APP_ID" not in os.environ
    assert "ADZUNA_APP_KEY" not in os.environ
