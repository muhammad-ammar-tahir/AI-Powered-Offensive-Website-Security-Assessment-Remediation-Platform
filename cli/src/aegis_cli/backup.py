"""Release-only backup and independent private restore. Never extract archive paths."""

import base64
import hashlib
import json
import os
import stat
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from .findings import session_token

LIMIT = 16 * 1024 * 1024
Key = Annotated[
    Path, typer.Option("--key-file", help="Separate private 32-byte recovery key.")
]


@contextmanager
def parent(path: Path):
    if ".." in path.parts or not path.name:
        raise ValueError
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(path.anchor or ".", flags)
    try:
        for part in path.parent.parts:
            if part == path.anchor:
                continue
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def private(path: Path, limit: int) -> bytes:
    with parent(path) as folder:
        fd = os.open(
            path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder
        )
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_mode & 0o077
                or info.st_nlink != 1
                or info.st_size > limit
            ):
                raise ValueError
            value = stream.read(limit + 1)
            if len(value) != info.st_size or (limit == 32 and len(value) != 32):
                raise ValueError
            return value


def capture(port: int, key: bytes) -> bytes:
    from . import checkout, compose, validate

    stack = checkout(port)
    validate(stack)
    result = compose(
        stack,
        "exec",
        "-T",
        "backend",
        "python",
        "-m",
        "app.services.backup",
        timeout=90,
        payload=key + session_token().encode("ascii"),
    )
    blob = base64.b64decode(result, validate=True)
    if not blob.startswith(b"AEGIS-P3-1\0") or not 40 < len(blob) <= LIMIT:
        raise ValueError
    return blob


def backup(ctx: typer.Context, output: Path, key_file: Key):
    """Save an encrypted release snapshot using a current head session."""
    from . import Problem

    try:
        key = private(key_file, 32)
        with parent(output) as folder:
            disk = os.fstatvfs(folder)
            if disk.f_bavail * disk.f_frsize < LIMIT + 8 * 1024**2:
                typer.echo("Low backup space. Free at least 24 MiB.", err=True)
                raise typer.Exit(5)
            fd = os.open(
                output.name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=folder,
            )
            try:
                with os.fdopen(fd, "wb") as stream:
                    blob = capture(ctx.obj or 8765, key)
                    stream.write(blob)
                    stream.flush()
                    os.fsync(fd)
                os.fsync(folder)
            except BaseException:
                os.unlink(output.name, dir_fd=folder)
                raise
        typer.echo(
            json.dumps({"bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()})
        )
    except Problem, OSError, ValueError:
        typer.echo(
            "Backup failed. Check release, head access, private key and new output path.",
            err=True,
        )
        raise typer.Exit(4) from None


def restore(archive: Path, key_file: Key, dry_run: bool = False, keep: bool = False):
    """Validate or restore into a fresh private database. --keep retains it stopped."""
    from . import Problem

    if keep and dry_run:
        raise typer.BadParameter("Choose --keep or --dry-run.")
    mode = "dry-run" if dry_run else "keep" if keep else "drill"
    try:
        typer.echo(json.dumps(recover(archive, key_file, mode)))
    except Problem, OSError, ValueError, subprocess.SubprocessError:
        typer.echo(
            "Restore failed. Check private files, key, version, backend venv, PostgreSQL and space.",
            err=True,
        )
        raise typer.Exit(4) from None


def recover(archive: Path, key_file: Path, mode: str) -> dict:
    from . import checkout_root

    payload = private(key_file, 32) + private(archive, LIMIT)
    backend = checkout_root() / "backend"
    result = subprocess.run(
        [str(backend / ".venv/bin/python"), "-m", "scripts.recovery", mode],
        cwd=backend,
        input=payload,
        capture_output=True,
        timeout=240,
        env={
            "PATH": os.environ["PATH"],
            "APP_ENV": "test",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        check=True,
    )
    return json.loads(result.stdout)
