"""Render the shipping manifest without a daemon, user settings or real secrets."""

import json
import os
import secrets
import shutil
from pathlib import Path

import httpx
import pytest

import aegis_cli as cli


@pytest.fixture(scope="module")
def release(tmp_path_factory):
    root = tmp_path_factory.mktemp("release")
    shutil.copyfile(
        Path(__file__).resolve().parents[2] / "compose.release.yaml",
        root / "compose.release.yaml",
    )
    (root / ".env.release").touch(mode=0o600)
    stack = cli.Stack(root, 8765)
    with pytest.MonkeyPatch.context() as patch:
        for key in list(os.environ):
            if key.startswith("AEGIS_"):
                patch.delenv(key)
        for suffix in (
            "DB_ADMIN",
            "DB_PASSWORD",
            "REDIS_PASSWORD",
            "APP_KEY",
            "SERVICE_KEY",
        ):
            patch.setenv("AEGIS_" + suffix, secrets.token_hex(32))
        patch.setenv("HOME", str(root))
        cli.validate(stack)
        return stack, cli.compose(stack, "config", "--format", "json")


def test_shipped_manifest(release):
    _, raw = release
    config = json.loads(raw)
    assert "docker.sock" not in raw
    services = config["services"]
    assert services["redis"]["image"] == "redis:7-alpine"
    for name, target in [("backend", "runtime"), ("postgres", "database")]:
        build = services[name]["build"]
        assert build["target"] == target
        assert build["dockerfile"] == "Dockerfile.release"
    assert services["backend"]["tmpfs"] == ["/tmp"]


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("backend", {"privileged": True}),
        ("postgres", {"cap_add": ["NET_ADMIN"]}),
        ("redis", {"ports": [{"host_ip": "127.0.0.1"}]}),
        ("backend", {"network_mode": "host"}),
        ("backend", {"pid": "host"}),
        (
            "backend",
            {
                "volumes": [
                    {
                        "type": "bind",
                        "source": "/var/run/docker.sock",
                        "target": "/socket",
                    }
                ]
            },
        ),
        ("backend", {"use_api_socket": True}),
        ("backend", {"command": ["unexpected"]}),
        ("redis", {"entrypoint": ["unexpected"]}),
        ("postgres", {"security_opt": []}),
        ("backend", {"user": "0"}),
        ("backend", {"cap_drop": []}),
    ],
)
def test_unsafe_release(release, monkeypatch, name, change):
    stack, raw = release
    config = json.loads(raw)
    config["services"][name].update(change)
    monkeypatch.setattr(cli, "compose", lambda *_: json.dumps(config))
    with pytest.raises(cli.Problem):
        cli.validate(stack)


def test_doctor_policy_mismatch(monkeypatch):
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **kw: httpx.Response(200, json={"network_testing": True}),
    )
    with pytest.raises(cli.Problem):
        cli.release_policy(8765, running=True)


def test_stopped_release_does_not_probe_unrelated_listener(monkeypatch, capsys):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: pytest.fail("unexpected probe"))
    cli.release_policy(8765, running=False)
    assert "unverified" in capsys.readouterr().out


def test_private_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AEGIS_ROOT", str(tmp_path))
    (tmp_path / "compose.release.yaml").touch()
    env = tmp_path / ".env.release"
    env.touch(mode=0o600)
    assert cli.checkout(8765).root == tmp_path
    env.chmod(0o644)
    with pytest.raises(cli.Problem):
        cli.checkout(8765)
    env.chmod(0o600)
    env.rename(tmp_path / "private")
    env.symlink_to(tmp_path / "private")
    with pytest.raises(cli.Problem):
        cli.checkout(8765)


@pytest.mark.parametrize("case", ["short", "reused", "missing"])
def test_release_config_rejection_is_sanitized(release, monkeypatch, case):
    stack, raw = release
    config = json.loads(raw)
    env = config["services"]["backend"]["environment"]
    marker = secrets.token_hex(32)
    env["APP_SECRET_KEY"] = marker
    if case == "missing":
        del env["SERVICE_AUTH_SECRET"]
    else:
        env["SERVICE_AUTH_SECRET"] = marker if case == "reused" else marker[:62]
    monkeypatch.setattr(cli, "compose", lambda *_: json.dumps(config))
    with pytest.raises(cli.Problem) as error:
        cli.validate(stack)
    assert marker not in str(error.value)


@pytest.mark.parametrize("case", ["database", "redis", "origin", "redis_image", "build_target"])
def test_release_rejects_destination_drift(release, monkeypatch, case):
    stack, raw = release
    config = json.loads(raw)
    services = config["services"]
    env = services["backend"]["environment"]
    if case == "database":
        env["DATABASE_URL"] = env["DATABASE_URL"].replace("@postgres:", "@other.invalid:")
    elif case == "redis":
        env["REDIS_URL"] = env["REDIS_URL"].replace("@redis:", "@other.invalid:")
    elif case == "origin":
        env["CORS_ORIGINS"] = "https://other.invalid"
    elif case == "redis_image":
        services["redis"]["image"] = "other.invalid/fixture"
    else:
        services["backend"]["build"]["target"] = "other"
    monkeypatch.setattr(cli, "compose", lambda *_: json.dumps(config))
    with pytest.raises(cli.Problem) as error:
        cli.validate(stack)
    assert "other.invalid" not in str(error.value)
