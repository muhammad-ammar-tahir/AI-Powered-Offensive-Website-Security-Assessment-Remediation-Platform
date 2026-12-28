"""Private, resumable Linux release bootstrap. No Docker access on import."""

import fcntl
import getpass
import json
import os
import platform
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import typer
from platformdirs import user_data_path

if TYPE_CHECKING:
    from . import Stack

KEYS = ("DB_ADMIN", "DB_PASSWORD", "REDIS_PASSWORD", "APP_KEY", "SERVICE_KEY")
RECOVER = "Check private installation permissions or restore matching settings and volumes from escrow."


def destination() -> Path:
    return user_data_path("aegis") / "release"


def private(path: Path, directory: bool = False) -> None:
    info = path.lstat()
    if info.st_uid != os.geteuid():
        raise ValueError
    if directory:
        if not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError
    elif (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or stat.S_IMODE(info.st_mode) not in (0o400, 0o600)
        or info.st_size > 8192
    ):
        raise ValueError


def managed(root: Path, port: int, *, pending: bool = False) -> Stack | None:
    from . import Problem, Stack

    home = destination()
    try:
        try:
            home.lstat()
        except FileNotFoundError:
            return None
        private(home.parent, True)
        private(home, True)
        if (root / ".env.release").exists(follow_symlinks=False):
            raise Problem(
                2, "Conflicting legacy and managed release settings. Check AEGIS_ROOT."
            )
        settings = home / ".env.release"
        private(settings)
        private(home / "installation.json")
        meta = json.loads((home / "installation.json").read_text())
        identity = UUID(meta["id"])
        if meta["root"] != str(root.resolve()):
            raise Problem(2, "Use the original release checkout. Check AEGIS_ROOT.")
        if meta["port"] != port:
            raise Problem(
                2,
                "Release port mismatch. Check AEGIS_PORT and use --release --port with the original installation port. Do not reinitialize.",
            )
        rows = settings.read_text().splitlines()
        if (
            len(rows) != len(KEYS)
            or any(
                not re.fullmatch(f"AEGIS_{key}=[0-9a-f]{{64}}", row)
                for key, row in zip(KEYS, rows, strict=True)
            )
            or len({row[-64:] for row in rows}) != len(KEYS)
        ):
            raise ValueError
        if (home / "initialized").exists(follow_symlinks=False):
            private(home / "initialized")
            if (home / "initialized").read_text() != str(identity):
                raise ValueError
        elif not pending:
            raise Problem(2, "Incomplete installation. Resume with aegis init.")
        return Stack(root, port, settings, "aegis_" + identity.hex)
    except OSError, ValueError, KeyError, TypeError, AttributeError:
        raise Problem(2, RECOVER) from None


def write(path: Path, text: str) -> None:
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
    ) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())


def prepare(folder: Path, root: Path, port: int) -> Stack:
    from . import Stack

    identity = uuid4()
    settings = folder / ".env.release"
    write(settings, "".join(f"AEGIS_{key}={secrets.token_hex(32)}\n" for key in KEYS))
    write(
        folder / "installation.json",
        json.dumps({"root": str(root), "port": port, "id": str(identity)}),
    )
    return Stack(root, port, settings, "aegis_" + identity.hex)


def docker(*args: str) -> str:
    from . import Problem

    try:
        return (
            subprocess.run(
                ["docker", "--host", "unix:///var/run/docker.sock", *args],
                env={
                    k: v
                    for k, v in os.environ.items()
                    if not k.startswith(("DOCKER_", "COMPOSE_"))
                },
                capture_output=True,
                check=True,
                timeout=12,
                stdin=subprocess.DEVNULL,
            )
            .stdout.decode()
            .strip()
        )
    except OSError, subprocess.SubprocessError:
        raise Problem(
            3, "Check Docker, Compose v2 and permission to use the local daemon."
        ) from None


def storage(project: str, *, required: bool) -> None:
    from . import Problem

    name = project + "_postgres_data"
    volumes = docker("volume", "ls", "--format", "{{.Name}}").splitlines()
    if required and name not in volumes:
        raise Problem(2, "Missing PostgreSQL volume. " + RECOVER)
    for key in ("postgres_data", "redis_data"):
        volume = project + "_" + key
        if volume in volumes:
            owner = docker(
                "volume",
                "inspect",
                "--format",
                '{{.Driver}} {{index .Labels "com.docker.compose.project"}} {{index .Labels "com.docker.compose.volume"}}',
                volume,
            )
            if owner != f"local {project} {key}":
                raise Problem(
                    2,
                    "Unexpected persistent volume ownership. Stop and verify storage.",
                )


def helper(root: Path, data: bytes | None = None) -> bytes:
    from . import Problem

    backend = root / "backend"
    try:
        return subprocess.run(
            [
                str(backend / ".venv/bin/python"),
                "-B",
                "-m",
                "scripts.first_head",
                *([] if data else ["--check"]),
            ],
            cwd=backend,
            env={"PATH": os.defpath},
            capture_output=True,
            check=True,
            timeout=20,
            input=data or b"",
        ).stdout
    except OSError, subprocess.SubprocessError:
        raise Problem(
            3, "Check the locked Python 3.14 backend environment and account input."
        ) from None


def check(root: Path, port: int, completed: bool) -> None:
    from . import Problem

    try:
        distro = platform.freedesktop_os_release()["ID"]
    except OSError:
        distro = "unknown Linux distribution"
    arch = platform.machine()
    if platform.system() != "Linux" or arch not in {"x86_64", "aarch64"}:
        raise Problem(3, "Requires Linux x86_64 or aarch64.")
    parent = destination().parent
    while not parent.exists():
        parent = parent.parent
    free = shutil.disk_usage(parent).free
    typer.echo(f"{distro} {arch}, {free // 2**20} MiB free on settings filesystem.")
    if free < 2**31 or not os.access(parent, os.W_OK | os.X_OK):
        raise Problem(2, "Require writable local storage and at least 2 GiB free.")
    for file in (
        "Dockerfile.release",
        "Dockerfile.release.dockerignore",
        "compose.release.yaml",
        "backend/uv.lock",
        "frontend/package-lock.json",
    ):
        if not (root / file).is_file() or not os.access(root / file, os.R_OK):
            raise Problem(
                2, "Check AEGIS_ROOT and read permission on the release build files."
            )
    helper(root)
    version = re.match(r"v?(\d+)\.(\d+)", docker("compose", "version", "--short"))
    if not version or tuple(map(int, version.groups())) < (2, 20):
        raise Problem(3, "Use Docker Compose 2.20 or newer.")
    if docker("info", "--format", "{{.OSType}}") != "linux":
        raise Problem(3, "A local Linux Docker engine is required.")
    drivers = json.loads(docker("info", "--format", "{{json .Plugins.Volume}}"))
    if not isinstance(drivers, list) or "local" not in drivers:
        raise Problem(3, "Docker local persistent volumes are required.")
    if not completed:
        try:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", port))
        except OSError:
            raise Problem(
                2,
                f"Cannot bind loopback port {port}. Check the listener before retrying.",
            ) from None


def credentials() -> dict[str, str]:
    from . import Problem

    if not sys.stdin.isatty():
        raise Problem(2, "First head setup requires a private interactive terminal.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        email = getpass.getpass("Head email (hidden): ").strip().lower()
        password = getpass.getpass("New password (12+ characters, max 72 bytes): ")
        confirmation = getpass.getpass("Confirm password: ")
    if (
        not re.fullmatch(
            r"[a-z0-9_+%-]+(?:\.[a-z0-9_+%-]+)*@(?:[a-z0-9]+(?:-[a-z0-9]+)*\.)+[a-z]{2,}",
            email,
        )
        or len(email) > 320
        or password != confirmation
        or len(password.strip()) < 12
        or len(password.encode()) > 72
    ):
        raise Problem(2, "Check email, password length and confirmation. Retry init.")
    return {"email": email, "password": password}


def bootstrap(stack: Stack) -> None:
    from . import Problem, compose

    assert stack.project
    identity = UUID(stack.project.removeprefix("aegis_"))
    compose(
        stack,
        "up",
        "-d",
        "--build",
        "--wait",
        "--wait-timeout",
        "120",
        "postgres",
        timeout=1200,
    )

    def sql(payload: bytes) -> str:
        return compose(
            stack,
            "exec",
            "-T",
            "postgres",
            "psql",
            "-X",
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            "aegis",
            payload=payload,
        ).strip()

    state = sql(
        f"""SELECT CASE
      WHEN EXISTS (SELECT FROM users WHERE id='{identity}' AND role='head' AND is_active)
       AND EXISTS (SELECT FROM audit_logs WHERE action='account.initial_head' AND target='{identity}')
      THEN 'initialized'
      WHEN NOT EXISTS (SELECT FROM users) AND NOT EXISTS (SELECT FROM audit_logs) THEN 'empty'
      ELSE 'occupied' END;""".encode()
    )
    if state == "empty":
        payload = json.dumps({"id": str(identity), "login": credentials()}).encode()
        attempt = destination() / "attempt"
        if not attempt.exists(follow_symlinks=False):
            write(attempt, str(identity))
        if sql(helper(stack.root, payload)) != "created":
            raise Problem(4, "Account creation not confirmed. Resume with init.")
    elif state != "initialized":
        raise Problem(2, "Existing database identity mismatch. No account changed.")
    with TemporaryDirectory(dir=destination()) as tmp:
        marker = Path(tmp) / "initialized"
        write(marker, str(identity))
        marker.rename(destination() / "initialized")


def run(port: int, install: bool) -> None:
    from . import Problem, checkout_root, validate

    root = checkout_root().resolve()
    home = destination()
    if (
        not home.is_absolute()
        or home.resolve().is_relative_to(root)
        or root.is_relative_to(home.resolve())
        or (root / ".env.release").exists(follow_symlinks=False)
    ):
        raise Problem(
            2,
            "Use separate installation storage and a checkout without legacy .env.release.",
        )
    stack = managed(root, port, pending=True)
    done = bool(stack and (home / "initialized").exists())
    if done and install:
        typer.echo("Already initialized. No account, key or database changes.")
        return
    if install and not sys.stdin.isatty():
        raise Problem(2, "Use a private interactive terminal for setup.")
    if home.parent.exists(follow_symlinks=False):
        private(home.parent, True)
    check(root, port, done)
    if not install and not stack:
        with TemporaryDirectory(dir="/tmp") as tmp:
            preview = prepare(Path(tmp), root, port)
            validate(preview)
            storage(preview.project, required=False)
    elif not install:
        validate(stack)
        storage(
            stack.project,
            required=done or (home / "attempt").exists(follow_symlinks=False),
        )
    else:
        home.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        private(home.parent, True)
        fd = os.open(home.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            stack = managed(root, port, pending=True)
            if not stack:
                with TemporaryDirectory(dir=home.parent) as tmp:
                    validate(prepare(Path(tmp), root, port))
                    Path(tmp).rename(home)
                    os.fsync(fd)
                stack = managed(root, port, pending=True)
            assert stack and stack.project
            validate(stack)
            if not (home / "initialized").exists():
                storage(
                    stack.project,
                    required=(home / "attempt").exists(follow_symlinks=False),
                )
                bootstrap(stack)
        finally:
            os.close(fd)
        typer.echo(
            "Head initialized. PostgreSQL running. Escrow the private release directory before start."
        )
        return
    typer.echo(
        f"Preflight OK. Loopback port {port}, local named volumes, no browser required."
    )


def command(ctx: typer.Context, install: bool) -> None:
    from . import Problem

    try:
        run(ctx.obj or 8765, install)
    except Problem as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.code) from None
    except OSError, ValueError, EOFError, getpass.GetPassWarning:
        typer.echo(
            "Check terminal, concurrent setup and private storage. Retry init safely.",
            err=True,
        )
        raise typer.Exit(2) from None


def preflight(ctx: typer.Context):
    """Check local release requirements without starting services."""
    command(ctx, False)


def init(ctx: typer.Context):
    """Initialize a private local release and its first head account."""
    command(ctx, True)
