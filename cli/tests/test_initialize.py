"""Real Compose rendering, synthetic interactive input and a fake local engine."""

import json
import secrets
import shutil
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

import aegis_cli as cli
from aegis_cli import initialize as setup

runner = CliRunner()


@pytest.fixture
def release(tmp_path, monkeypatch):
    root = tmp_path / "source tree"
    root.mkdir()
    for name in (
        "Dockerfile.release",
        "Dockerfile.release.dockerignore",
        "backend/uv.lock",
        "frontend/package-lock.json",
    ):
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).touch()
    shutil.copy(Path(__file__).resolve().parents[2] / "compose.release.yaml", root)
    monkeypatch.setenv("AEGIS_ROOT", str(root))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "local data"))
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "AEGIS_PORT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(setup, "sys", MagicMock())
    monkeypatch.setattr(setup.socket, "socket", MagicMock())
    monkeypatch.setattr(setup.shutil, "disk_usage", lambda path: MagicMock(free=2**34))
    monkeypatch.setattr(setup.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(
        setup.platform, "freedesktop_os_release", lambda: {"ID": "fixture"}
    )
    db = {"state": "empty", "writes": 0, "volume": None, "interrupt": False}

    def engine(*args):
        if args[0] == "compose":
            return "v2.37.0"
        if args[-1] == "{{json .Plugins.Volume}}":
            return '["local"]'
        if args[0] == "info":
            return "linux"
        if args[:2] == ("volume", "ls"):
            return db["volume"] or ""
        if args[:2] == ("volume", "inspect"):
            return f"local {db['project']} postgres_data"
        pytest.fail("unexpected Docker operation")

    monkeypatch.setattr(setup, "docker", engine)
    password = secrets.token_hex(16)
    monkeypatch.setattr(
        setup.getpass,
        "getpass",
        MagicMock(side_effect=["admin@example.invalid", password, password]),
    )

    def helper(root, data=None):
        if data:
            assert json.loads(data)["login"]["password"] == password
        return b"transaction"

    monkeypatch.setattr(setup, "helper", helper)
    compose = cli.compose

    def fake(stack, *args, payload=None, **kwargs):
        if args[0] in ("version", "config"):
            return compose(stack, *args, **kwargs)
        if args[0] == "up":
            assert args[-1] == "postgres"
            db["project"] = stack.project
            db["volume"] = stack.project + "_postgres_data"
            return ""
        assert args[:4] == ("exec", "-T", "postgres", "psql")
        if payload.startswith(b"SELECT"):
            return db["state"]
        assert payload == b"transaction"
        db["writes"] += 1
        db["state"] = "initialized"
        if db["interrupt"]:
            raise cli.Problem(4, "Disconnected")
        return "created"

    monkeypatch.setattr(cli, "compose", fake)
    return root, setup.destination(), db, password


def invoke(*args):
    return runner.invoke(cli.app, list(args), catch_exceptions=False)


def test_headless_repeat_and_recovery(release, monkeypatch):
    root, home, db, password = release
    monkeypatch.setenv("AEGIS_APP_KEY", "invalid-override")
    assert invoke("preflight").exit_code == 0 and not home.exists()
    first = invoke("init")
    assert first.exit_code == 0, first.output
    assert not (root / ".env.release").exists()
    assert (
        invoke("--release", "dashboard").output.strip()
        == "http://127.0.0.1:8765/dashboard"
    )
    settings = home / ".env.release"
    saved = settings.read_bytes()
    assert settings.stat().st_mode & 0o777 == 0o600
    assert home.stat().st_mode & 0o777 == 0o700
    assert password not in first.output and password.encode() not in saved
    assert all(
        row.split("=")[1] not in first.output for row in saved.decode().splitlines()
    )
    stack = cli.checkout(8765)
    assert stack.project == db["project"]
    assert invoke("init").exit_code == 0
    assert (
        db["writes"] == 1
        and stack == cli.checkout(8765)
        and settings.read_bytes() == saved
    )
    settings.unlink()
    assert invoke("init").exit_code == 2 and not settings.exists()
    setup.write(settings, saved.decode())
    assert invoke("init").exit_code == 0 and db["writes"] == 1
    db["volume"] = None
    assert invoke("--release", "start").exit_code == 2


def test_interrupted_commit(release):
    _, home, db, _ = release
    db["interrupt"] = True
    assert invoke("init").exit_code == 4
    saved = (home / ".env.release").read_bytes()
    with pytest.raises(cli.Problem, match="Incomplete"):
        cli.checkout(8765)
    assert invoke("init").exit_code == 0
    assert db["writes"] == 1 and (home / ".env.release").read_bytes() == saved


def test_interrupted_prompt(release, monkeypatch):
    _, home, db, _ = release
    with monkeypatch.context() as patch:
        patch.setattr(setup.getpass, "getpass", MagicMock(side_effect=EOFError))
        assert invoke("init").exit_code == 2
    saved = (home / ".env.release").read_bytes()
    assert invoke("init").exit_code == 0
    assert db["writes"] == 1 and (home / ".env.release").read_bytes() == saved


@pytest.mark.parametrize(
    "case",
    ["occupied", "missing", "legacy", "space", "pipe", "overlap", "wrong_permissions"],
)
def test_refuse_before_publication(release, monkeypatch, case):
    root, home, db, _ = release
    if case == "occupied":
        setup.socket.socket.return_value.__enter__.return_value.bind.side_effect = (
            OSError
        )
    elif case == "missing":
        monkeypatch.setattr(
            setup, "docker", MagicMock(side_effect=cli.Problem(3, "missing"))
        )
    elif case == "legacy":
        (root / ".env.release").touch()
    elif case == "space":
        monkeypatch.setattr(setup.shutil, "disk_usage", lambda path: MagicMock(free=1))
    elif case == "pipe":
        setup.sys.stdin.isatty.return_value = False
    elif case == "overlap":
        monkeypatch.setenv("XDG_DATA_HOME", str(root))
    else:
        home.parent.mkdir(parents=True)
        home.parent.chmod(0o755)
    assert invoke("init").exit_code == (3 if case == "missing" else 2)
    assert not setup.destination().exists() and db["volume"] is None


def test_existing_database(release):
    _, home, db, _ = release
    db["state"] = "occupied"
    assert invoke("init").exit_code == 2
    assert not (home / "initialized").exists() and db["writes"] == 0


def test_custom_port_and_private_prompt(release, monkeypatch):
    _, home, db, _ = release
    flags = ["--release", "--port", "9888"]
    with monkeypatch.context() as patch:
        patch.setattr(
            setup.getpass,
            "getpass",
            MagicMock(side_effect=setup.getpass.GetPassWarning),
        )
        assert invoke(*flags, "init").exit_code == 2
    assert db["writes"] == 0
    assert invoke(*flags, "init").exit_code == 0
    assert invoke("init").exit_code == 2
    mismatch = invoke("--release", "doctor")
    assert mismatch.exit_code == 2
    assert "Release port mismatch" in mismatch.output
    assert "AEGIS_PORT" in mismatch.output and "--release --port" in mismatch.output
    assert "9888" not in mismatch.output
    assert cli.checkout(9888).port == 9888
    (home / ".env.release").chmod(0o644)
    assert invoke(*flags, "init").exit_code == 2
    assert db["writes"] == 1


def test_missing_volume_after_uncertain_commit(release):
    _, _, db, _ = release
    db["interrupt"] = True
    assert invoke("init").exit_code == 4
    db["volume"] = None
    assert invoke("init").exit_code == 2
    assert db["volume"] is None and db["writes"] == 1
