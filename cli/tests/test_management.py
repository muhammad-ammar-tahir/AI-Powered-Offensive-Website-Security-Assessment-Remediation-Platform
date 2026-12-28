import json
import secrets
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

import aegis_cli as cli

runner = CliRunner()


@pytest.fixture
def core(tmp_path, monkeypatch):
    root = tmp_path / "AEGIS checkout with spaces"
    (root / "backend").mkdir(parents=True)
    for filename in (*cli.FILES, ".env", "backend/.env"):
        (root / filename).touch()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AEGIS_ROOT", str(root))
    monkeypatch.setenv("COMPOSE_PROFILES", "privileged")
    monkeypatch.setenv("DOCKER_HOST", "tcp://remote.invalid")
    manifest = {name: {} for name in cli.CORE}
    manifest["backend"] = {
        "depends_on": {"redis": {}, "postgres": {}},
        "volumes": [
            {"type": "bind", "source": str(root / "backend"), "target": "/app"}
        ],
    }
    calls = []

    def fake(argv, **kwargs):
        assert argv[:4] == [
            "docker",
            "--host",
            "unix:///var/run/docker.sock",
            "compose",
        ]
        assert not kwargs.get("shell")
        assert kwargs["cwd"] == root
        assert kwargs["env"]["COMPOSE_PROFILES"] == ""
        assert "DOCKER_HOST" not in kwargs["env"]
        assert argv[4:10] == [
            "--env-file",
            str(root / ".env"),
            "-f",
            str(root / cli.FILES[0]),
            "-f",
            str(root / cli.FILES[1]),
        ]
        assert kwargs["timeout"] > 0
        calls.append(argv[10:])
        output = ""
        if argv[10] == "config":
            output = json.dumps({"services": manifest})
        elif argv[10] == "ps":
            output = "\n".join(
                json.dumps({"Service": name, "State": "running"}) for name in cli.CORE
            )
        return subprocess.CompletedProcess(argv, 0, stdout=output.encode())

    def ready(url, **kwargs):
        assert url == "http://127.0.0.1:8000/ready"
        assert kwargs == {"timeout": 2, "trust_env": False, "follow_redirects": False}
        return httpx.Response(200, json={"status": "ready"})

    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.setattr(httpx, "get", ready)
    return root, manifest, calls


def test_repeated_management(core):
    _, _, calls = core
    for command in ["doctor", "start", "start", "stop", "stop"]:
        result = runner.invoke(cli.app, [command])
        assert result.exit_code == 0, result.exception
    assert [args for args in calls if args[0] in ("up", "stop")] == [
        ["up", "-d", "--build", "--no-deps", "postgres", "redis", "backend"],
    ] * 2 + [["stop", "backend", "redis", "postgres"]] * 2
    before = calls.copy()
    assert runner.invoke(cli.app, ["start", "worker"]).exit_code == 2
    assert runner.invoke(cli.app, ["stop", "--volumes"]).exit_code == 2
    assert calls == before


@pytest.mark.parametrize(
    "unsafe",
    [
        {"privileged": True},
        {"profiles": ["privileged"]},
        {
            "volumes": [
                {"type": "bind", "source": "/var/run/docker.sock", "target": "/socket"}
            ]
        },
        {"depends_on": {"supervisor": {}}},
        {"ports": [{"host_ip": "0.0.0.0"}]},
    ],
)
def test_unsafe_manifest_is_rejected(core, unsafe):
    _, manifest, calls = core
    manifest["backend"].update(unsafe)
    assert runner.invoke(cli.app, ["start"]).exit_code == 2
    assert all(args[0] in {"version", "config"} for args in calls)


def test_config_and_status_outside_checkout(core, monkeypatch, tmp_path):
    root, _, calls = core
    monkeypatch.delenv("AEGIS_ROOT")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "aegis").mkdir()
    (tmp_path / "aegis/config.toml").write_text(f'root = "{root}"')
    result = runner.invoke(cli.app, ["status", "--json"])
    assert result.exit_code == 0, result.exception
    assert json.loads(result.stdout) == {
        "api": "ready",
        "services": dict.fromkeys(cli.CORE, "running"),
        "ok": True,
        "error": None,
    }
    assert calls == [["ps", "--all", "--format", "json", *cli.CORE]]
    monkeypatch.setenv("AEGIS_ROOT", "../relative")
    assert runner.invoke(cli.app, ["doctor"]).exit_code == 2


def test_missing_docker(core, monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", missing)
    assert runner.invoke(cli.app, ["doctor"]).exit_code == 3
    result = runner.invoke(cli.app, ["status", "--json"])
    assert result.exit_code == 3
    assert "Install Docker" in json.loads(result.stdout)["error"]


@pytest.mark.parametrize("api", ["unavailable", "degraded"])
def test_backend_outage(core, monkeypatch, api):
    def outage(*args, **kwargs):
        if api == "degraded":
            return httpx.Response(503, text="private fixture")
        raise httpx.ConnectError("private fixture")

    monkeypatch.setattr(httpx, "get", outage)
    result = runner.invoke(cli.app, ["status", "--json"])
    assert result.exit_code == 5
    assert json.loads(result.stdout)["api"] == api
    assert "private fixture" not in result.output


def test_timeout_redacted(core, monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("private fixture", 15)

    monkeypatch.setattr(subprocess, "run", timeout)
    result = runner.invoke(cli.app, ["start"])
    assert result.exit_code == 4
    assert "private fixture" not in result.output


def test_headless_dashboard(core, monkeypatch):
    for key in ("DISPLAY", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(key, raising=False)
    result = runner.invoke(cli.app, ["dashboard"])
    assert result.exit_code == 0
    assert result.stdout.strip() == cli.DASHBOARD
    assert not core[2]


def test_absent_project_never_probes_another_local_api(core, monkeypatch):
    monkeypatch.setattr(cli, "services", lambda root: dict.fromkeys(cli.CORE, "absent"))
    monkeypatch.setattr(cli, "readiness", lambda: pytest.fail("unexpected probe"))
    result = runner.invoke(cli.app, ["status", "--json"])
    assert result.exit_code == 5
    data = json.loads(result.stdout)
    assert data["api"] == "not_checked"
    assert "aegis doctor" in data["error"] and "--release" not in data["error"]


def test_entrypoint_flags_outside_checkout(tmp_path):
    for option, expected in [("--version", "aegis 0.2.1"), ("--help", "doctor")]:
        result = subprocess.run(
            [Path(sys.executable).with_name("aegis"), option],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        assert expected in result.stdout


def test_release_stack_is_separate(core, monkeypatch):
    root, manifest, _ = core
    (root / "compose.release.yaml").touch()
    (root / ".env.release").touch(mode=0o600)
    for name, target in (("backend", "runtime"), ("postgres", "database")):
        manifest[name]["build"] = {
            "context": str(root),
            "dockerfile": "Dockerfile.release",
            "target": target,
        }
    manifest["redis"]["image"] = "redis:7-alpine"
    manifest["postgres"]["environment"] = {
        "POSTGRES_DB": "aegis",
        "POSTGRES_PASSWORD": secrets.token_hex(32),
        "AEGIS_DB_PASSWORD": secrets.token_hex(32),
    }
    manifest["redis"]["environment"] = {"REDIS_PASSWORD": secrets.token_hex(32)}
    for name in ("postgres", "redis"):
        manifest[name].update(user=name, networks={"data": {}})
    for service in manifest.values():
        service.update(cap_drop=["ALL"], security_opt=["no-new-privileges:true"])
    manifest["redis"]["command"] = [
        "sh",
        "-ec",
        'exec redis-server --appendonly yes --requirepass "$$REDIS_PASSWORD"',
    ]
    db_password = manifest["postgres"]["environment"]["AEGIS_DB_PASSWORD"]
    redis_password = manifest["redis"]["environment"]["REDIS_PASSWORD"]
    manifest["backend"].update(
        read_only=True,
        environment={
            "APP_ENV": "production",
            "DATABASE_URL": f"postgresql+psycopg://aegis:{db_password}@postgres:5432/aegis",
            "REDIS_URL": f"redis://:{redis_password}@redis:6379/0",
            "CORS_ORIGINS": "http://127.0.0.1:9876",
            "APP_SECRET_KEY": secrets.token_hex(32),
            "SERVICE_AUTH_SECRET": secrets.token_hex(32),
            "LOCAL_REPORT_WORKER": "true",
            "SUPERVISOR_URL": "",
            "FIREWALL_URL": "",
        },
        networks={"default": {}, "data": {}},
        user="10001:10001",
        volumes=[],
        ports=[{"host_ip": "127.0.0.1", "published": "9876", "target": 8765}],
    )
    calls = []
    state = "running"

    def docker(argv, **kwargs):
        assert argv[4:8] == [
            "--env-file",
            str(root / ".env.release"),
            "-f",
            str(root / "compose.release.yaml"),
        ]
        assert kwargs["env"]["AEGIS_PORT"] == "9876"
        calls.append(argv[8:])
        output = json.dumps(
            {
                "services": manifest,
                "networks": {"data": {"internal": True}, "default": {}},
            }
        )
        if argv[8] == "ps":
            output = json.dumps(
                [{"Service": name, "State": state} for name in cli.CORE]
            )
        return subprocess.CompletedProcess(argv, 0, stdout=output.encode())

    def ready(url, **kwargs):
        if url == "http://127.0.0.1:9876/api/v1/capabilities":
            assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
            return httpx.Response(
                200,
                json={
                    "local_only": True,
                    "network_testing": False,
                    "scan_jobs": False,
                    "external_ai": False,
                },
            )
        assert url == "http://127.0.0.1:9876/ready"
        return httpx.Response(200, json={"status": "ready"})

    monkeypatch.setattr(subprocess, "run", docker)
    monkeypatch.setattr(httpx, "get", ready)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    flags = ["--release", "--port", "9876"]
    output = runner.invoke(cli.app, [*flags, "doctor"]).output
    assert "Development" not in output
    assert "Runtime policy confirmed" in output and "network testing" in output
    assert "Release checkout" in runner.invoke(cli.app, [*flags, "doctor"]).output
    assert (
        runner.invoke(cli.app, [*flags, "dashboard"]).stdout.strip()
        == "http://127.0.0.1:9876/dashboard"
    )
    assert (
        runner.invoke(cli.app, ["--release", "dashboard"]).stdout.strip()
        == "http://127.0.0.1:8765/dashboard"
    )
    for cmd in ("start", "status", "stop"):
        assert runner.invoke(cli.app, [*flags, cmd]).exit_code == 0
    assert [
        "up",
        "-d",
        "--build",
        "--wait",
        "--wait-timeout",
        "120",
        *cli.CORE,
    ] in calls
    assert ["stop", *reversed(cli.CORE)] in calls
    state = "exited"
    monkeypatch.setattr(
        httpx, "get", lambda *a, **kw: pytest.fail("unexpected HTTP probe")
    )
    stopped = runner.invoke(cli.app, [*flags, "doctor"])
    assert stopped.exit_code == 0
    assert "Runtime policy unverified" in stopped.output
    assert "Custom port selected" in stopped.output
    result = runner.invoke(cli.app, [*flags, "status", "--json"])
    assert result.exit_code == 5
    data = json.loads(result.stdout)
    assert not data["ok"] and data["api"] == "not_checked"
    assert "Backend stopped" in data["error"]
    assert "aegis --release --port PORT doctor" in data["error"]
    assert all(args[0] in {"up", "stop", "version", "config", "ps"} for args in calls)
    assert not any("--volumes" in args or "-v" in args for args in calls)
    manifest["redis"]["ports"] = [{"host_ip": "127.0.0.1"}]
    assert runner.invoke(cli.app, [*flags, "doctor"]).exit_code == 2
    assert (
        runner.invoke(cli.app, ["--release", "--port", "65536", "start"]).exit_code == 2
    )


def test_doctor_warns_about_shadowed_checkout_without_running_other_cli(
    core, monkeypatch
):
    root, _, calls = core
    launcher = root / "cli/.venv/bin/aegis"
    launcher.parent.mkdir(parents=True)
    launcher.touch(mode=0o700)
    other = root / "old-bin"
    other.mkdir()
    (other / "aegis").touch(mode=0o700)
    monkeypatch.setenv("PATH", str(other))
    result = runner.invoke(cli.app, ["doctor"])
    assert result.exit_code == 0
    assert "type -a aegis" in result.stderr and "--version" in result.stderr
    assert "compose.infrastructure.yaml" in result.stdout
    assert "compose.backend.yaml" in result.stdout
    assert str(root) not in result.output
    assert [args[0] for args in calls] == ["version", "config", "ps"]
    monkeypatch.setenv("PATH", str(launcher.parent))
    assert not runner.invoke(cli.app, ["doctor"]).stderr


@pytest.mark.parametrize(
    "flags,manifest",
    [([], "compose.backend.yaml"), (["--release"], "compose.release.yaml")],
)
def test_missing_checkout_before_docker(core, monkeypatch, flags, manifest):
    root, _, calls = core
    monkeypatch.setenv("AEGIS_ROOT", str(root / "missing"))
    result = runner.invoke(cli.app, [*flags, "doctor"])
    assert result.exit_code == 2
    assert manifest in result.output and "AEGIS_ROOT" in result.output
    assert not calls
