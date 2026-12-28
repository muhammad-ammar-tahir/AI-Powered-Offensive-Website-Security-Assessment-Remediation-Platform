"""Local management only. The API remains responsible for application policy."""

import json
import os
import re
import shutil
import stat
import subprocess
import tomllib
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import httpx
import typer
from platformdirs import user_config_path
from rich.console import Console

from .backup import backup, restore
from .findings import app as findings_app
from .initialize import init, managed, preflight, storage
from .reports import app as reports_app
from .updates import app as update_app
from .updates import pending, uninstall

app = typer.Typer(
    no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False
)
app.add_typer(update_app, name="update")
app.command()(uninstall)
app.command()(init)
app.command()(preflight)
app.command()(backup)
app.command()(restore)
app.add_typer(findings_app, name="findings")
app.add_typer(reports_app, name="reports")
CORE = ("postgres", "redis", "backend")
FILES = ("compose.infrastructure.yaml", "compose.backend.yaml")
DASHBOARD = "http://127.0.0.1:5173/dashboard"
READY = "http://127.0.0.1:8000/ready"


class Problem(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def print_version(value: bool) -> None:
    if value:
        typer.echo(f"aegis {version('aegis-management')}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    release: Annotated[
        bool, typer.Option("--release", help="Use the compiled local stack.")
    ] = False,
    port: Annotated[
        int | None, typer.Option("--port", min=1024, max=65535, envvar="AEGIS_PORT")
    ] = None,
    show_version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=print_version,
            is_eager=True,
            help="Show the installed version.",
        ),
    ] = False,
):
    """Manage the local AEGIS API, PostgreSQL and Redis."""

    if port and not release:
        raise typer.BadParameter("--port requires --release")
    ctx.obj = (port or 8765) if release else None


@dataclass(frozen=True)
class Stack:
    root: Path
    port: int | None
    settings: Path | None = None
    project: str | None = None


def checkout_root() -> Path:
    value = os.getenv("AEGIS_ROOT")
    if value is None:
        config = user_config_path("aegis") / "config.toml"
        try:
            value = tomllib.loads(config.read_text(encoding="utf-8")).get("root")
        except FileNotFoundError:
            # Editable installs have a checkout. Wheels require explicit configuration.
            value = str(Path(__file__).resolve().parents[3])
        except OSError, ValueError:
            raise Problem(
                2, "Check aegis/config.toml syntax and permissions."
            ) from None
    if not isinstance(value, str) or not Path(value).is_absolute() or "\0" in value:
        raise Problem(2, "Set AEGIS_ROOT to the absolute trusted checkout path.")
    return Path(value)


def require_release_manifest(root: Path) -> None:
    if not (root / "compose.release.yaml").is_file():
        raise Problem(
            2, "Release manifest missing. Check AEGIS_ROOT for compose.release.yaml."
        )


def checkout(port: int | None) -> Stack:
    root = checkout_root()
    if port:
        if installed := managed(root, port):
            return installed
        require_release_manifest(root)
        if not (root / ".env.release").is_file():
            raise Problem(
                2,
                "Release settings missing. Check the original operator account, checkout and installation data.",
            )
        try:
            info = (root / ".env.release").lstat()
        except OSError:
            raise Problem(2, "Cannot inspect release settings.") from None
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) not in {0o400, 0o600}
            or info.st_nlink != 1
        ):
            raise Problem(
                2, "Use an owner-only regular .env.release file (0400 or 0600)."
            )
        return Stack(root, port)
    if not all((root / name).is_file() for name in FILES):
        raise Problem(
            2,
            "Development requires compose.infrastructure.yaml and compose.backend.yaml. "
            "Set AEGIS_ROOT or use --release for the compiled stack.",
        )
    if not all((root / name).is_file() for name in (".env", "backend/.env")):
        raise Problem(2, "Check .env and backend/.env against docs/dev-setup.md.")
    return Stack(root, None)


def command_hint(port: int | None, action: str) -> str:
    if port is None:
        return f"aegis {action}"
    custom = " --port PORT" if port != 8765 else ""
    return f"aegis --release{custom} {action}"


def describe_selection(port: int | None) -> None:
    mode = (
        "Release (compose.release.yaml)"
        if port
        else "Development (" + ", ".join(FILES) + ")"
    )
    typer.echo(f"aegis {version('aegis-management')} · {mode}")
    if port and port != 8765:
        typer.echo(
            "Custom port selected. Use the original installation port for every command."
        )
    root = checkout_root()
    if port:
        require_release_manifest(root)
    launcher = root / "cli/.venv/bin/aegis"
    selected = shutil.which("aegis")
    try:
        if launcher.is_file() and (not selected or not launcher.samefile(selected)):
            typer.echo(
                "PATH does not select this checkout's CLI. Check type -a aegis and "
                "compare --version with cli/.venv/bin/aegis from the trusted checkout.",
                err=True,
            )
    except OSError:
        typer.echo("Cannot verify CLI selection. Check type -a aegis.", err=True)


def compose(
    stack: Stack, *args: str, timeout: int = 15, payload: bytes | None = None
) -> str:
    root = stack.root
    files = ("compose.release.yaml",) if stack.port else FILES
    command = [
        "docker",
        "--host",
        "unix:///var/run/docker.sock",
        "compose",
        "--env-file",
        str(stack.settings or root / (".env.release" if stack.port else ".env")),
        *(["-p", stack.project] if stack.project else []),
        *(part for file in files for part in ("-f", str(root / file))),
        *args,
    ]
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("DOCKER_", "COMPOSE_"))
    }
    if stack.project:
        env = {k: v for k, v in env.items() if not k.startswith("AEGIS_")}
    env["COMPOSE_PROFILES"] = ""
    if stack.port:
        env["AEGIS_PORT"] = str(stack.port)
    try:
        result = subprocess.run(
            command,
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL if payload is None else None,
            input=payload,
            capture_output=True,
            timeout=timeout,
            check=True,
        )
    except FileNotFoundError:
        raise Problem(3, "Install Docker with Compose v2 and check PATH.") from None
    except subprocess.TimeoutExpired:
        raise Problem(
            4,
            f"Compose timed out. Check the local daemon and run {command_hint(stack.port, 'status')}.",
        ) from None
    except OSError, subprocess.CalledProcessError:
        raise Problem(
            3 if args[0] in ("version", "ps") else 4,
            "Check Docker Compose v2, access to /var/run/docker.sock and "
            + ("release settings." if stack.port else "development settings."),
        ) from None
    return result.stdout.decode(errors="replace")


def validate_release(config: dict, stack: Stack) -> None:
    """Check the resolved local stack before any management operation."""
    services = config["services"]
    postgres = services["postgres"]["environment"]
    backend = services["backend"]["environment"]
    credentials = [
        postgres["POSTGRES_PASSWORD"],
        postgres["AEGIS_DB_PASSWORD"],
        services["redis"]["environment"]["REDIS_PASSWORD"],
        backend["APP_SECRET_KEY"],
        backend["SERVICE_AUTH_SECRET"],
    ]
    if len(set(credentials)) != len(credentials) or not all(
        re.fullmatch("[0-9a-f]{64}", value) for value in credentials
    ):
        raise ValueError
    # Compare the entire resolved endpoints, including credentials and database.
    # Never print either side of a mismatch.
    redis = services["redis"]
    password = postgres["AEGIS_DB_PASSWORD"]
    if (
        postgres["POSTGRES_DB"] != "aegis"
        or backend["DATABASE_URL"]
        != f"postgresql+psycopg://aegis:{password}@postgres:5432/aegis"
        or backend["REDIS_URL"]
        != f"redis://:{redis['environment']['REDIS_PASSWORD']}@redis:6379/0"
        or backend["CORS_ORIGINS"] != f"http://127.0.0.1:{stack.port}"
        or redis["image"] != "redis:7-alpine"
        or "build" in redis
    ):
        raise ValueError
    for name, target in (("backend", "runtime"), ("postgres", "database")):
        if "image" in services[name] or services[name]["build"] != {
            "context": str(stack.root.resolve()),
            "dockerfile": "Dockerfile.release",
            "target": target,
        }:
            raise ValueError
    networks = config["networks"]
    if set(networks) != {"default", "data"} or not networks["data"]["internal"]:
        raise ValueError
    for network in networks.values():
        if (
            network.get("external")
            or network.get("driver", "bridge") != "bridge"
            or network.get("driver_opts")
        ):
            raise ValueError
    if stack.project:
        if config["name"] != stack.project or set(config["volumes"]) != {
            "postgres_data",
            "redis_data",
        }:
            raise ValueError
        for service, path in (
            ("postgres", "/var/lib/postgresql/data"),
            ("redis", "/data"),
        ):
            key = service + "_data"
            if config["volumes"][key]["name"] != f"{stack.project}_{key}":
                raise ValueError
            mounts = services[service]["volumes"]
            if (
                len(mounts) != 1
                or mounts[0].get("read_only")
                or (mounts[0]["type"], mounts[0]["source"], mounts[0]["target"])
                != ("volume", key, path)
            ):
                raise ValueError
    for volume in config.get("volumes", {}).values():
        if (
            volume.get("external")
            or volume.get("driver_opts")
            or volume.get("driver", "local") != "local"
        ):
            raise ValueError
    for name, service in config["services"].items():
        if (
            service.get("cap_drop") != ["ALL"]
            or service.get("security_opt") != ["no-new-privileges:true"]
            or any(
                service.get(key)
                for key in (
                    "entrypoint",
                    "network_mode",
                    "pid",
                    "ipc",
                    "uts",
                    "userns_mode",
                    "device_cgroup_rules",
                    "gpus",
                    "runtime",
                    "secrets",
                    "configs",
                    "post_start",
                    "pre_stop",
                    "use_api_socket",
                    "volumes_from",
                )
            )
        ):
            raise ValueError
        data_environment = {
            "redis": {"REDIS_PASSWORD"},
            "postgres": {"POSTGRES_DB", "POSTGRES_PASSWORD", "AEGIS_DB_PASSWORD"},
        }
        if (
            name in data_environment
            and set(service.get("environment", {})) - data_environment[name]
        ):
            raise ValueError
        command = service.get("command")
        if name == "redis":
            if command != [
                "sh",
                "-ec",
                'exec redis-server --appendonly yes --requirepass "$$REDIS_PASSWORD"',
            ]:
                raise ValueError
        elif command is not None:
            raise ValueError
        if name == "backend":
            env = service["environment"]
            if (
                not service.get("read_only")
                or service.get("volumes")
                or set(service["networks"]) != {"default", "data"}
                or env["APP_ENV"] != "production"
                or env["LOCAL_REPORT_WORKER"] != "true"
                or env["SUPERVISOR_URL"]
                or env["FIREWALL_URL"]
                or set(env)
                - {
                    "APP_ENV",
                    "LOCAL_REPORT_WORKER",
                    "APP_SECRET_KEY",
                    "SERVICE_AUTH_SECRET",
                    "DATABASE_URL",
                    "REDIS_URL",
                    "CORS_ORIGINS",
                    "SUPERVISOR_URL",
                    "FIREWALL_URL",
                }
            ):
                raise ValueError


def validate(stack: Stack) -> None:
    compose(stack, "version")
    try:
        config = json.loads(compose(stack, "config", "--format", "json"))
        services = config["services"]
        if stack.port:
            validate_release(config, stack)
            if set(services) != set(CORE):
                raise ValueError
            ports = services["backend"]["ports"]
            if (
                len(ports) != 1
                or ports[0]["published"] != str(stack.port)
                or ports[0]["target"] != 8765
            ):
                raise ValueError
        for name in CORE:
            service = services[name]
            if (
                service.get("privileged")
                or service.get("cap_add")
                or service.get("devices")
                or service.get("network_mode") == "host"
                or service.get("volumes_from")
                or service.get("profiles")
                or not set(service.get("depends_on", {})) <= set(CORE)
            ):
                raise ValueError
            if stack.port:
                if (
                    service.get("user")
                    not in {
                        "postgres": ["postgres"],
                        "redis": ["redis"],
                        "backend": ["10001:10001"],
                    }[name]
                ):
                    raise ValueError
                if name != "backend" and (
                    service.get("ports") or set(service["networks"]) != {"data"}
                ):
                    raise ValueError
            for port in service.get("ports", []):
                if port.get("host_ip") != "127.0.0.1":
                    raise ValueError
            for mount in service.get("volumes", []):
                if mount["type"] == "volume" and mount.get("source") in (
                    None,
                    "postgres_data",
                    "redis_data",
                ):
                    continue
                if not (
                    not stack.port
                    and name == "backend"
                    and mount["type"] == "bind"
                    and mount["source"] == str(stack.root / "backend")
                    and mount["target"] == "/app"
                ):
                    raise ValueError
    except ValueError, KeyError, TypeError, AttributeError:
        raise Problem(
            2, "Unexpected core Compose settings. Check the trusted manifests."
        ) from None


def services(stack: Stack) -> dict[str, str]:
    output = compose(stack, "ps", "--all", "--format", "json", *CORE).strip()
    states = dict.fromkeys(CORE, "absent")
    try:
        rows = (
            json.loads(output)
            if output.startswith("[")
            else [json.loads(line) for line in output.splitlines()]
        )
        for row in rows:
            name, state = row["Service"], row["State"]
            if name in states:
                states[name] = (
                    state
                    if state
                    in (
                        "running",
                        "exited",
                        "created",
                        "restarting",
                        "paused",
                        "dead",
                        "removing",
                    )
                    else "unknown"
                )
    except KeyError, ValueError, TypeError:
        raise Problem(
            4, "Unexpected Compose status. Check your Compose version."
        ) from None
    return states


def readiness(port: int | None) -> str:
    url = f"http://127.0.0.1:{port}/ready" if port else READY
    try:
        response = httpx.get(url, timeout=2, trust_env=False, follow_redirects=False)
        if response.status_code == 200 and response.json() == {"status": "ready"}:
            return "ready"
        if response.status_code == 503:
            return "degraded"
    except httpx.HTTPError, ValueError:
        pass
    return "unavailable"


@app.command()
def status(
    ctx: typer.Context,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON only.")] = False,
):
    """Show core container states and API readiness."""
    states = dict.fromkeys(CORE, "unknown")
    error = None
    code = 0
    try:
        states = services(checkout(ctx.obj))
    except Problem as problem:
        code, error = problem.code, str(problem)
    api = readiness(ctx.obj) if states["backend"] == "running" else "not_checked"
    if not code and (api != "ready" or any(s != "running" for s in states.values())):
        code = 5
        if states["backend"] in {"exited", "absent"}:
            error = (
                "Backend stopped or absent. API not checked. "
                f"Confirm the installation with {command_hint(ctx.obj, 'doctor')} "
                f"before using {command_hint(ctx.obj, 'start')}."
            )
        else:
            error = f"Core unavailable. Check {command_hint(ctx.obj, 'doctor')}."
    if as_json:
        typer.echo(
            json.dumps({"services": states, "api": api, "ok": not code, "error": error})
        )
    else:
        for name, state in states.items():
            Console().print(f"{name}: {state}")
        Console().print(f"API readiness: {api}")
        if error:
            typer.echo(error, err=True)
    raise typer.Exit(code)


def release_policy(port: int, *, running: bool) -> None:
    typer.echo(
        "Release policy requires network testing, scan jobs and external AI disabled."
    )
    if not running:
        typer.echo("Runtime policy unverified. Release API is stopped.")
        return
    try:
        response = httpx.get(
            f"http://127.0.0.1:{port}/api/v1/capabilities",
            timeout=2,
            trust_env=False,
            follow_redirects=False,
        )
        if response.status_code != 200:
            raise ValueError
        policy = response.json()
    except httpx.HTTPError, ValueError:
        raise Problem(
            5, "Runtime policy unverified. Check the running local API."
        ) from None
    if (
        not isinstance(policy, dict)
        or policy.get("local_only") is not True
        or any(
            policy.get(key) is not False
            for key in ("network_testing", "scan_jobs", "external_ai")
        )
    ):
        raise Problem(5, "Runtime policy mismatch. Check the local release.")
    typer.echo("Runtime policy confirmed.")


def manage(action: str, port: int | None) -> None:
    try:
        if action == "doctor":
            describe_selection(port)
        stack = checkout(port)
        validate(stack)
        if action == "doctor":
            states = services(stack)
            if port:
                release_policy(port, running=states["backend"] == "running")
            else:
                typer.echo("Development checkout. Real network testing is disabled.")
            typer.echo(
                ("Release" if port else "Development")
                + " checkout, core Compose configuration and local Docker access OK."
            )
            return
        if action == "start":
            if stack.project:
                if pending():
                    raise Problem(
                        4,
                        "Incomplete update. Check aegis update status before starting.",
                    )
                storage(stack.project, required=True)
            flags = ("--wait", "--wait-timeout", "120") if port else ("--no-deps",)
            compose(
                stack,
                "up",
                "-d",
                "--build",
                *flags,
                *CORE,
                timeout=1200 if port else 600,
            )
            typer.echo(
                f"Core start requested. Check readiness with {command_hint(port, 'status')}."
            )
        elif action == "stop":
            compose(stack, "stop", *reversed(CORE), timeout=90)
            typer.echo("Core stopped. Volumes retained.")
    except Problem as problem:
        typer.echo(str(problem), err=True)
        raise typer.Exit(problem.code) from None


@app.command()
def doctor(ctx: typer.Context):
    """Check the checkout, Compose configuration and Docker access without starting services."""
    manage("doctor", ctx.obj)


@app.command()
def start(ctx: typer.Context):
    """Start the local API and data services."""
    manage("start", ctx.obj)


@app.command()
def stop(ctx: typer.Context):
    """Stop only the local core and retain its data."""
    manage("stop", ctx.obj)


@app.command()
def dashboard(ctx: typer.Context):
    """Open the selected React dashboard or print its URL when headless."""
    url = f"http://127.0.0.1:{ctx.obj}/dashboard" if ctx.obj else DASHBOARD
    typer.echo(url)
    if os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"):
        try:
            subprocess.run(
                ["xdg-open", url],
                check=True,
                timeout=10,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError, subprocess.SubprocessError:
            typer.echo("Open the printed URL manually. Check xdg-open.", err=True)
            raise typer.Exit(6) from None
