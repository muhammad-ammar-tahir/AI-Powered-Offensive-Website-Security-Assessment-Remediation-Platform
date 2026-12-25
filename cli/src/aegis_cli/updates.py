"""Offline native package handoff. The platform manager alone installs binaries."""

import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
from contextlib import contextmanager
from importlib.metadata import distributions
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import typer
from platformdirs import user_config_path

from .backup import LIMIT, Key, backup, private, recover
from .initialize import destination, storage, write
from .initialize import private as secure

if TYPE_CHECKING:
    from . import Stack

app = typer.Typer(
    help="Verify local native releases. No downloads or implicit migrations."
)
MAX_PACKAGE = 256 * 1024 * 1024
COMPLETE = {"healthy", "rolled-back"}


def current() -> Path:
    return destination() / "update"


def read_state() -> dict:
    folder = current()
    secure(folder, True)
    secure(folder / "state.json")
    return json.loads((folder / "state.json").read_text())


def pending() -> bool:
    from . import Problem

    try:
        return (
            current().exists(follow_symlinks=False)
            and read_state()["phase"] not in COMPLETE
        )
    except OSError, ValueError, KeyError, TypeError:
        raise Problem(
            4, "Invalid update state. Preserve the backup and inspect the installation."
        ) from None


def record(folder: Path, state: dict, phase: str) -> None:
    state["phase"] = phase
    with TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp) / "state"
        write(path, json.dumps(state))
        path.replace(folder / "state.json")
    sync(folder)


def sync(folder: Path) -> None:
    fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def installation(ctx: typer.Context):
    from . import Problem, checkout, validate

    try:
        stack = checkout(ctx.obj or 8765)
        if not stack.project:
            raise Problem(2, "Updates require a managed native installation.")
        validate(stack)
        fd = os.open(destination(), os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield stack
        finally:
            os.close(fd)
    except Problem as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.code) from None
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        subprocess.SubprocessError,
    ):
        typer.echo(
            "Update refused. Check tools, private files, lock and signed package metadata. Preserve existing backups.",
            err=True,
        )
        raise typer.Exit(4) from None


def tool(*args: str) -> str:
    return (
        subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=45,
            env={"PATH": os.defpath, "LC_ALL": "C"},
        )
        .stdout.decode()
        .strip()
    )


def copy_input(src: Path, dest: Path, limit: int) -> None:
    fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
            raise ValueError
        with os.fdopen(
            os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
        ) as out:
            remaining = info.st_size
            while remaining:
                block = stream.read(min(remaining, 1024 * 1024))
                if not block:
                    raise ValueError
                out.write(block)
                remaining -= len(block)
            out.flush()
            os.fsync(out.fileno())


def digest(path: Path) -> str:
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or not 0 < info.st_size <= MAX_PACKAGE
        or info.st_nlink != 1
    ):
        raise ValueError
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def number(value: str) -> tuple[int, ...]:
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}", value):
        raise ValueError
    return tuple(map(int, value.split(".")))


def installed(stack: Stack) -> str:
    versions = [
        d.version
        for d in distributions(path=[str(stack.root / "cli/deps")])
        if d.metadata["Name"] == "aegis-management"
    ]
    if len(versions) != 1:
        raise ValueError
    number(versions[0])
    return versions[0]


def fingerprint(root: Path) -> str:
    """Hash the complete package-owned runtime, independently of installation prefix."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError
    result = hashlib.sha256()
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            raise ValueError
        if item.is_dir():
            continue
        if not item.is_file():
            raise ValueError
        result.update(item.relative_to(root).as_posix().encode() + b"\0")
        with item.open("rb") as stream:
            result.update(hashlib.file_digest(stream, "sha256").digest())
    return result.hexdigest()


def check_runtime(stack: Stack, plan: dict, role: str):
    from . import Problem

    if (
        installed(stack) != plan[role]
        or fingerprint(stack.root) != plan["runtime"][role]
    ):
        raise Problem(
            4,
            "Installed runtime differs from signed release. Verify the native package transaction.",
        )


def verify(folder: Path, source: Path | None = None) -> dict:
    from . import Problem

    key = user_config_path("aegis") / "release.pem"
    secure(key)
    manifest = folder / "release.json"
    signature = folder / "release.sig"
    if source:
        for dest in (manifest, signature):
            copy_input(source / dest.name, dest, 8192)
    secure(manifest)
    secure(signature)
    try:
        tool(
            "/usr/bin/openssl",
            "dgst",
            "-sha256",
            "-verify",
            str(key),
            "-signature",
            str(signature),
            str(manifest),
        )
    except subprocess.CalledProcessError:
        raise Problem(
            4, "Invalid release signature. Check the pinned public key."
        ) from None
    plan = json.loads(manifest.read_bytes())
    if (
        set(plan) != {"format", "schema", "previous", "candidate", "sha256", "runtime"}
        or any(
            set(plan[k]) != {"previous", "candidate"}
            or any(not re.fullmatch("[0-9a-f]{64}", v) for v in plan[k].values())
            for k in ("sha256", "runtime")
        )
        or plan["format"] not in ("deb", "rpm")
        or not re.fullmatch("[0-9a-f]{12}", plan["schema"])
        or number(plan["candidate"]) <= number(plan["previous"])
    ):
        raise ValueError
    for role in ("previous", "candidate"):
        package = folder / (role + "." + plan["format"])
        if source:
            copy_input(source / package.name, package, MAX_PACKAGE)
        if digest(package) != plan["sha256"][role]:
            raise Problem(4, "Package digest mismatch. Refusing the update.")
        if plan["format"] == "deb":
            meta = tool(
                "dpkg-deb",
                "--show",
                "--showformat=${Package} ${Version} ${Architecture}",
                str(package),
            )
            arch = "amd64"
        else:
            with TemporaryDirectory() as db:
                meta = tool(
                    "rpm",
                    "--dbpath",
                    db,
                    "-qp",
                    "--queryformat",
                    "%{NAME} %{VERSION}-%{RELEASE} %{ARCH}",
                    str(package),
                )
            arch = "x86_64"
        if meta != f"aegis-local {plan[role]}-1 {arch}":
            raise Problem(4, "Wrong package name, version or architecture.")
    return plan


def compatible(stack: Stack, plan: dict) -> None:
    from . import Problem, compose

    storage(stack.project, required=True)
    revision = compose(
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
        "aegis",
        "-d",
        "aegis",
        "-c",
        "SELECT version_num FROM public.alembic_version;",
    ).strip()
    if revision != plan["schema"]:
        raise Problem(
            4, "Incompatible database revision. No migration or downgrade attempted."
        )


def check_backup(folder: Path, key: Path, state: dict, plan: dict) -> None:
    from . import Problem

    archive = folder / "before.aegis"
    if (
        hashlib.sha256(private(archive, LIMIT)).hexdigest() != state["backup"]
        or recover(archive, key, "dry-run")["manifest"]["revision"] != plan["schema"]
    ):
        raise Problem(4, "Backup or schema mismatch. Preserve the original archive.")


@app.command()
def stage(ctx: typer.Context, bundle: Path, key_file: Key):
    """Verify a local signed pair and capture a head-authorized encrypted backup."""
    from . import Problem

    with installation(ctx) as stack:
        if pending():
            raise Problem(4, "Update in progress. Check aegis update status.")
        with TemporaryDirectory(dir=destination()) as tmp:
            folder = Path(tmp)
            plan = verify(folder, bundle)
            check_runtime(stack, plan, "previous")
            compatible(stack, plan)
            archive = folder / "before.aegis"
            backup(ctx, archive, key_file)
            state = {
                "project": stack.project,
                "plan": digest(folder / "release.json"),
                "backup": digest(archive),
            }
            check_backup(folder, key_file, state, plan)
            record(folder, state, "staged")
            if current().exists():
                history = destination() / ("saved-" + read_state()["backup"])
                if not re.fullmatch(
                    "saved-[0-9a-f]{64}", history.name
                ) or history.exists(follow_symlinks=False):
                    raise ValueError
                current().rename(history)
            folder.rename(current())
            sync(destination())
        typer.echo(
            f"Verified {plan['previous']} -> {plan['candidate']}. Install candidate.{plan['format']} from {current()} with the native package manager, then run update activate."
        )


def switch(ctx: typer.Context, key: Path, rollback: bool):
    from . import Problem, compose, readiness, release_policy, services

    with installation(ctx) as stack:
        folder = current()
        state = read_state()
        plan = verify(folder)
        if state["phase"] == "rolled-back" or (
            state["phase"] == "healthy" and not rollback
        ):
            raise Problem(
                4,
                "Transaction already complete. Stage a fresh update before activating again.",
            )
        if state["project"] != stack.project or state["plan"] != digest(
            folder / "release.json"
        ):
            raise ValueError
        role = "previous" if rollback else "candidate"
        version = installed(stack)
        if version not in (plan["candidate"], plan["previous"]):
            raise Problem(
                4, "Unexpected installation version. Check native package ownership."
            )
        check_runtime(
            stack, plan, "candidate" if version == plan["candidate"] else "previous"
        )
        compatible(stack, plan)
        check_backup(folder, key, state, plan)
        if version != plan[role]:
            raise Problem(
                4,
                f"Install verified {role}.{plan['format']} from {folder} using the native package manager and repeat this command.",
            )
        record(folder, state, "rolling-back" if rollback else "activating")
        try:
            compose(
                stack,
                "up",
                "-d",
                "--build",
                "--no-deps",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "120",
                "backend",
                timeout=1200,
            )
            compatible(stack, plan)
            if (
                any(s != "running" for s in services(stack).values())
                or readiness(stack.port) != "ready"
            ):
                raise Problem(5, "Release not ready.")
            release_policy(stack.port, running=True)
        except Problem:
            record(folder, state, "failed")
            try:
                compose(stack, "stop", "backend", timeout=90)
            except Problem:
                raise Problem(
                    5,
                    "Health verification failed and backend stop was not confirmed. Check service status immediately.",
                ) from None
            raise Problem(
                5,
                "Health verification failed. Preserve the backup. Retry or use update rollback.",
            ) from None
        phase = "rolled-back" if rollback else "healthy"
        record(folder, state, phase)
        typer.echo(f"Release {version} {phase}. Database revision unchanged.")


@app.command()
def activate(ctx: typer.Context, key_file: Key):
    """Recheck the staged release and rebuild only the installed API and GUI."""
    switch(ctx, key_file, False)


@app.command()
def rollback(ctx: typer.Context, key_file: Key):
    """Validate rollback eligibility and restart the reinstalled previous runtime."""
    switch(ctx, key_file, True)


@app.command()
def status(ctx: typer.Context):
    """Show the installed version and durable update phase."""
    with installation(ctx) as stack:
        phase = read_state()["phase"] if current().exists() else "none"
        if phase not in COMPLETE | {
            "staged",
            "failed",
            "rolling-back",
            "activating",
            "none",
        }:
            raise ValueError
        typer.echo(f"Installed {installed(stack)}. Update phase {phase}.")


def uninstall(
    preview: bool = typer.Option(
        False, "--preview", help="Show the default non-destructive plan."
    ),
):
    """Preview native removal only. No services, files or volumes are changed."""
    typer.echo(
        "Preview only. Stop the release before removing aegis-local with its package manager."
    )
    typer.echo("Remove /usr/bin/aegis, /usr/lib/aegis and optional aegis.desktop.")
    typer.echo(
        "Preserve configuration, signing keys, encrypted backups, exports, logs and PostgreSQL/Redis volumes."
    )
    typer.echo("Purge requires a separate operator confirmation. See docs/updates.md.")
