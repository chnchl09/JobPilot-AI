import importlib


def test_runner_uses_configured_waitress_listener(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBPILOT_DATABASE", str(tmp_path / "runner.sqlite3"))
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.setenv("PORT", "5055")
    monkeypatch.setenv("WAITRESS_THREADS", "2")
    runner = importlib.import_module("backend.run")
    calls = []
    monkeypatch.setattr(
        runner, "serve", lambda *args, **kwargs: calls.append((args, kwargs))
    )

    runner.main()

    assert calls == [
        (
            (runner.app,),
            {
                "host": "127.0.0.1",
                "port": 5055,
                "threads": 2,
                "ident": "JobPilot",
            },
        )
    ]
