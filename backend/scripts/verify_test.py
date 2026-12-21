"""Run from backend with uv run --frozen python -m scripts.verify_test."""

import argparse
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlsplit

from tests.config_guard import generate_test_config, read_test_config

ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-m"]
PREFLIGHT = "tests/unit/test_test_config.py"


def run(label: str, command: list[str], env: dict[str, str], timeout: int) -> None:
    print(f"START {label}", flush=True)
    try:
        result = subprocess.run(
            command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f"FAIL {label} ({type(exc).__name__})") from None
    # Never forward command output that could contain credentials, URLs or test data.
    if command[:3] == [*PYTHON, "pytest"]:
        for line in result.stdout.splitlines():
            if re.search(r" in [0-9.]+s", line):
                counts = re.findall(r"\d+ (?:passed|failed|skipped|errors?|warnings?)", line)
                if counts:
                    print(", ".join(counts))
            match = re.match(
                r"(FAILED|ERROR|SKIPPED)(?: \[\d+\])? (tests/[\w/]+\.py(?:::\w+)*)", line
            )
            if match:
                print(*match.groups())
    if command[:3] == [*PYTHON, "pytest"] and re.search(r"\d+ skipped", result.stdout):
        raise SystemExit(f"FAIL {label} (unexpected skip)")
    if result.returncode:
        raise SystemExit(f"FAIL {label} (exit {result.returncode})")
    print(f"PASS {label}", flush=True)


def check_connections() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from redis import Redis
    from sqlalchemy import create_engine, text

    config = read_test_config(Path(os.environ["AEGIS_TEST_ENV_FILE"]))
    engine = create_engine(config["DATABASE_URL"], connect_args={"connect_timeout": 3})
    with engine.connect() as conn:
        identity = conn.execute(text("SELECT current_database(), current_user")).one()
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        if tuple(identity) != ("aegis_test", "security_test") or not head or revision != head:
            raise RuntimeError("Database identity or revision mismatch")
    for index, key in enumerate(("REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND")):
        with Redis.from_url(config[key], socket_connect_timeout=2, socket_timeout=2) as client:
            if not client.ping() or int(client.client_info()["db"]) != index:
                raise RuntimeError("Unexpected Redis connection")


def check_development_compose(directory: Path, credentials: dict[str, str]) -> None:
    """Render only a copy with generated inputs. Never inspect the real env files."""
    manifests = ["compose.infrastructure.yaml", "compose.backend.yaml"]
    command = ["docker", "compose", "--env-file", ".env", "-p", "b1_render"]
    for name in manifests:
        shutil.copyfile(ROOT.parent / name, directory / name)
        command.extend(["-f", name])
    (directory / "backend").mkdir()
    (directory / "backend/.env").write_text(
        f"APP_SECRET_KEY={secrets.token_hex(32)}\nAPP_ENV=fixture\n"
    )
    values = {
        **credentials,
        "APP_ENV": "development",
        "POSTGRES_USER": "fixture",
        "POSTGRES_DB": "fixture",
        "DATABASE_URL": "postgresql+psycopg://fixture@postgres/fixture",
        "REDIS_PASSWORD_URLENCODED": quote(credentials["REDIS_PASSWORD"], safe=""),
    }
    (directory / ".env").write_text("".join(f"{k}={v}\n" for k, v in values.items()))
    result = subprocess.run(
        [*command, "config", "--format", "json"], cwd=directory,
        env={"PATH": os.environ["PATH"], "HOME": str(directory)},
        capture_output=True, check=True, timeout=15,
    )
    services = json.loads(result.stdout)["services"]
    if set(services) != {"backend", "worker", "postgres", "redis"}:
        raise RuntimeError("Unexpected default development services")
    if services["redis"]["environment"]["REDIS_PASSWORD"] != credentials["REDIS_PASSWORD"]:
        raise RuntimeError("Redis service requires the raw password")
    for name in ("backend", "worker"):
        environment = services[name]["environment"]
        for db, key in enumerate(("REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND")):
            url = urlsplit(environment.get(key, ""))
            if (
                (url.scheme, url.hostname, url.port, url.path) != ("redis", "redis", 6379, f"/{db}")
                or url.password != values["REDIS_PASSWORD_URLENCODED"]
                or url.query or url.fragment
            ):
                raise RuntimeError(f"Invalid {name} {key} mapping")
    print("PASS Compose backend and worker redis:6379 app 0 broker 1 results 2", flush=True)
    ports = services["backend"]["ports"]
    if len(ports) != 1 or ports[0]["host_ip"] != "127.0.0.1" or ports[0]["published"] != "8000":
        raise RuntimeError("Invalid development API binding")
    for service in services.values():
        if any(port.get("host_ip") != "127.0.0.1" for port in service.get("ports", [])):
            raise RuntimeError("Non-loopback port")
    if services["backend"]["environment"]["APP_ENV"] != "development":
        raise RuntimeError("Unexpected application environment")
    print("PASS B1 development Compose: loopback API, no privileged services", flush=True)


def verify(
    directory: Path, preflight_only: bool, b1: bool = False, b2: bool = False,
    b3: bool = False, b4: bool = False, b5: bool = False, b6: bool = False,
    o1: bool = False, o2: bool = False,
) -> None:
    path = directory / ".env.test"
    credentials = generate_test_config(path, reserved=o1)
    inherited = ("HOME", "PATH", "LANG", "XDG_RUNTIME_DIR")
    env = {key: os.environ[key] for key in inherited if key in os.environ}
    env.update(
        read_test_config(path),
        AEGIS_TEST_ENV_FILE=str(path),
        APP_SECRET_KEY=secrets.token_hex(32),
        PGCONNECT_TIMEOUT="3",
        SUPERVISOR_URL="http://127.0.0.1:0",
        FIREWALL_URL="http://127.0.0.1:0",
    )
    pytest = [*PYTHON, "pytest", "-q", "--tb=no", "-rfsE", "--disable-warnings"]
    run("01 configuration guards and Redis selection 0/1/2", [*pytest, PREFLIGHT], env, 60)
    if b1 or o1:
        check_development_compose(directory, credentials)
    if b1:
        run("B1 import, invalid secrets and bounded outages",
            [*pytest, "tests/unit/test_readiness.py"], env, 100)
    if preflight_only:
        return

    for port in (55432, 56379):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                raise SystemExit(f"FAIL 01 loopback port {port} unavailable") from None
    host = os.environ.get("DOCKER_HOST", "unix:///var/run/docker.sock")
    if not host.startswith("unix:///"):
        raise SystemExit("FAIL 01 local Docker socket required")
    project = "aegis_test_" + secrets.token_hex(12)
    print(f"Disposable project {project}", flush=True)
    compose = [
        "docker", "compose", "--env-file", "/dev/null", "-p", project,
        "-f", "tests/compose.test.yaml",
    ]
    docker_env = {**env, **credentials, "DOCKER_HOST": host}
    try:
        run(
            "01 disposable readiness",
            [*compose, "up", "-d", "--wait", "--wait-timeout", "45"],
            docker_env,
            180,
        )
        if b2:
            # Bootstrap only inside the freshly created tmpfs service. No grants.
            setup = (
                "CREATE ROLE b2_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE; "
                "CREATE SCHEMA b2_fresh AUTHORIZATION b2_owner; "
                "CREATE SCHEMA b2_upgrade AUTHORIZATION b2_owner; "
                "CREATE SCHEMA b2_rollback AUTHORIZATION b2_owner;"
            )
            run(
                "B2 disposable schema owner",
                [*compose, "exec", "-T", "postgres", "psql", "-X", "-U", "security_test",
                 "-d", "aegis_test", "-v", "ON_ERROR_STOP=1", "-c", setup],
                docker_env, 30,
            )
            run(
                "B2 fresh, retained upgrade, constraints and rollback copy",
                [*pytest, "tests/migration_cases.py"], env, 120,
            )
            return
        run("01 migration", [*PYTHON, "alembic", "upgrade", "head"], env, 90)
        run(
            "01 database identity, Alembic head and authenticated Redis 0/1/2",
            [*PYTHON, "scripts.verify_test", "--connections"],
            env,
            30,
        )
        if o2:
            run(
                "O2 job state and transaction integrity",
                [*pytest, "tests/unit/test_scan_state.py",
                 "tests/unit/test_scan_lifecycle_concurrency.py::test_concurrent_transitions_only_one_succeeds",
                 "tests/unit/test_worker_execution_ownership.py",
                 "tests/test_scan_honesty.py::test_simulation_scan_not_marked_as_security_assessment",
                 "tests/unit/test_cleanup_transactions.py", "-k", "not cleanup_processor"],
                env, 150,
            )
            return
        if o1:
            health = [*pytest, "tests/integration/test_celery_real_worker.py"]
            run("O1 health task and result isolation", health, env, 60)
            run("O1 WebSocket endpoints", [*pytest, "tests/test_ws_delivery.py"], env, 60)
            run("O1 stop disposable Redis", [*compose, "stop", "-t", "5", "redis"], docker_env, 30)
            run("O1 bounded failed publish", [*pytest, "tests/queue_outage.py"], env, 20)
            run(
                "O1 restore disposable Redis",
                [*compose, "up", "-d", "--wait", "--wait-timeout", "30", "redis"],
                docker_env, 50,
            )
            run("O1 recovered health task", health, env, 60)
            return
        if b6:
            from scripts.verify_browser import verify_browser

            verify_browser(directory, env)
            return
        if b5:
            run(
                "B5 configuration and audit",
                [*pytest, "tests/unit/test_projects.py", "tests/unit/test_audit_logs.py"],
                env, 180,
            )
            return
        if b4:
            access = "tests/unit/test_security_hardening.py::"
            run(
                "B4 project ownership and scope approvals",
                [*pytest, "tests/unit/test_projects.py",
                 access + "test_project_access_unit_dependencies",
                 access + "test_non_member_gets_403_on_every_project_and_scan_endpoint"],
                env, 120,
            )
            return
        if b3:
            run(
                "B3 authentication and roles",
                [*pytest, "tests/unit/test_auth.py", "tests/unit/test_security_hardening.py"],
                env, 180,
            )
            return
        if b1:
            probe_command = [*pytest, "tests/integration/test_api_readiness.py"]
            run("B1 startup, health and readiness", probe_command, env, 45)
            run("B1 isolated Redis outage", [*compose, "stop", "-t", "5", "redis"], docker_env, 30)
            run(
                "B1 healthy but degraded", probe_command,
                {**env, "AEGIS_EXPECT_READY": "degraded"}, 45
            )
            return
        run(
            "01 Celery health task",
            [*pytest, "tests/integration/test_celery_real_worker.py"],
            env,
            90,
        )
        run(
            "backend baseline",
            [*pytest, "tests/unit", "tests/test_scan_honesty.py", "tests/test_ws_delivery.py"],
            env,
            900,
        )
    finally:
        run("01 project teardown", [*compose, "down", "--timeout", "10"], docker_env, 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    phase = parser.add_mutually_exclusive_group()
    phase.add_argument("--b1", action="store_true")
    phase.add_argument("--b2", action="store_true")
    phase.add_argument("--b3", action="store_true")
    phase.add_argument("--b4", action="store_true")
    phase.add_argument("--b5", action="store_true")
    phase.add_argument("--b6", action="store_true")
    phase.add_argument("--o1", action="store_true")
    phase.add_argument("--o2", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--connections", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.connections:
            check_connections()
        else:
            with TemporaryDirectory(prefix="aegis_test_") as temporary:
                verify(
                    Path(temporary), args.preflight, args.b1, args.b2, args.b3, args.b4,
                    args.b5, args.b6, args.o1, args.o2,
                )
    except Exception as exc:
        raise SystemExit(f"FAIL 01 ({type(exc).__name__})") from None
