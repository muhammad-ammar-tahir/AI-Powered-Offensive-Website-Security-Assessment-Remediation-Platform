import json
import socket
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.services.report_exports import MAX_BYTES, codec, generate
from app.services.report_snapshot import snapshot
from scripts.report_examples import inputs


def long_export() -> bytes:
    report, batches, pairs = inputs(96)
    report.title = "file:///canary"
    for f, o in pairs:
        f.component = "https://canary.invalid"
        o.evidence["rule"] = f"case-{o.ordinal}-{f.id.int}"
    return codec.dump_json(snapshot(report, batches, pairs))


def test_offline_formats(monkeypatch: pytest.MonkeyPatch) -> None:
    data = long_export()
    denied = Mock(side_effect=AssertionError("External resource requested"))
    with monkeypatch.context() as scoped:
        for obj, key in [
            (socket.socket, "connect"),
            (socket, "getaddrinfo"),
            (Path, "open"),
            ("builtins", "open"),
        ]:
            if obj == "builtins":
                scoped.setattr("builtins.open", denied)
            else:
                scoped.setattr(obj, key, denied)
        files = generate(data)
    denied.assert_not_called()
    assert all(b"canary" not in blob for blob in files.values())
    assert b"file:" not in files["html"] and b"/URI" not in files["pdf"]
    assert files["pdf"].startswith(b"%PDF-")
    doc = json.loads(files["json"])
    sarif = json.loads(files["sarif"])
    assert doc["synthetic"] and doc["partial"] and doc["source_type"] == "imported"
    assert sarif["version"] == "2.1.0"
    run = sarif["runs"][0]
    assert run["properties"]["project"] == doc["project"]
    assert len(run["results"]) == len(doc["groups"]) == 96
    for item, group in zip(run["results"], doc["groups"], strict=True):
        assert item["fingerprints"]["aegisGroup/v1"] == group["id"]
        assert item["properties"]["records"] == group["records"]
    assert b"96 groups" in files["html"]


def test_snapshot_limit() -> None:
    with pytest.raises(ValueError, match="limit"):
        generate(b" " * (MAX_BYTES + 1))


def test_private_worker_registry() -> None:
    """Celery registers tasks at import, so isolate the worker from API test imports."""
    import os
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
from app.workers.celery_app import celery_app
celery_app.loader.import_default_modules()
assert sorted(t for t in celery_app.tasks if not t.startswith('celery.')) == [
    'app.services.report_jobs.expire_reports', 'app.services.report_jobs.export_task',
]
assert set(celery_app.conf.beat_schedule) == {'expire-reports'}
assert not celery_app.conf.worker_enable_remote_control
assert 'app.workers.tasks' not in __import__('sys').modules
""",
        ],
        capture_output=True,
        timeout=30,
        env={**os.environ, "AEGIS_REPORTS_ONLY": "1"},
    )
    assert result.returncode == 0


def test_production_api_offline(tmp_path: Path) -> None:
    """Import outside the checkout so production cannot read a developer .env."""
    import secrets
    import subprocess
    import sys

    from tests.config_guard import generate_test_config, read_test_config

    path = tmp_path / ".env.test"
    generate_test_config(path)
    env = read_test_config(path)
    env.update(
        PYTHONPATH=str(Path(__file__).resolve().parents[2]),
        APP_SECRET_KEY=secrets.token_hex(32),
        APP_ENV="production",
        LOCAL_REPORT_WORKER="true",
        SUPERVISOR_URL="",
        FIREWALL_URL="",
        AI_GEMINI_MODEL="fixture",
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from unittest.mock import patch
with (
    patch("socket.socket.connect") as connect,
    patch("socket.getaddrinfo") as dns,
    patch("docker.from_env") as docker,
    patch("subprocess.Popen") as spawn,
):
    from app.main import app
    from app.api.v1 import capabilities
    from app.services.ai_providers import model_for
    from app.workers.celery_app import celery_app
    celery_app.loader.import_default_modules()
    assert app.openapi_url is None
    assert capabilities() == dict(local_only=True, network_testing=False,
                                  external_ai=False, scan_jobs=False)
    assert model_for("gemini", None) is None
    assert "app.workers.tasks" not in sys.modules
    assert set(celery_app.conf.beat_schedule) == {"expire-reports"}
    assert not celery_app.conf.worker_enable_remote_control
    for blocked in (connect, dns, docker, spawn):
        blocked.assert_not_called()
""",
        ],
        cwd=tmp_path,
        capture_output=True,
        timeout=30,
        env=env,
    )
    assert result.returncode == 0
