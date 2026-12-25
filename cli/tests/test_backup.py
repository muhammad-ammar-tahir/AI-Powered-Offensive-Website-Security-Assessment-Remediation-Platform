import base64
import json
import os
import secrets
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

import aegis_cli as cli

runner = CliRunner()


@pytest.fixture
def files(tmp_path, monkeypatch):
    key = tmp_path / "private"
    key.touch(mode=0o600)
    key.write_bytes(secrets.token_bytes(32))
    monkeypatch.setattr(cli, "checkout", lambda port: cli.Stack(tmp_path, port))
    monkeypatch.setattr(cli, "validate", lambda stack: None)
    return key, tmp_path / "new archive"


def test_backup_private_exclusive(files, monkeypatch):
    key, dest = files
    token = secrets.token_urlsafe(32)
    blob = b"AEGIS-P3-1\0" + secrets.token_bytes(64)
    calls = []

    def compose(stack, *args, **kwargs):
        calls.append(args)
        assert args == ("exec", "-T", "backend", "python", "-m", "app.services.backup")
        assert kwargs["payload"] == key.read_bytes() + token.encode()
        return base64.b64encode(blob).decode()

    monkeypatch.setattr(cli, "compose", compose)
    args = ["backup", str(dest), "--key-file", str(key)]
    result = runner.invoke(cli.app, args, input=token + "\n")
    assert result.exit_code == 0 and json.loads(result.stdout)["bytes"] == len(blob)
    assert token not in result.output and dest.stat().st_mode & 0o777 == 0o600
    assert runner.invoke(cli.app, args).exit_code == 4
    assert len(calls) == 1 and dest.read_bytes() == blob


@pytest.mark.parametrize(
    "case", ["link", "traversal", "public_key", "key_link", "archive_link", "fifo"]
)
def test_unsafe_paths(files, case):
    key, dest = files
    link = dest.parent / "alias"
    link.symlink_to(dest.parent)
    command = "backup"
    if case == "link":
        dest = link / dest.name
    if case == "traversal":
        dest = dest.parent / ".." / dest.name
    if case == "public_key":
        key.chmod(0o644)
    if case == "key_link":
        key = link / key.name
    if case == "archive_link":
        dest.symlink_to(key)
        command = "restore"
    if case == "fifo":
        os.mkfifo(dest)
        command = "restore"
    assert (
        runner.invoke(cli.app, [command, str(dest), "--key-file", str(key)]).exit_code
        == 4
    )


def test_low_space(files, monkeypatch):
    key, dest = files
    monkeypatch.setattr(
        os, "fstatvfs", lambda fd: SimpleNamespace(f_bavail=1, f_frsize=4096)
    )
    result = runner.invoke(cli.app, ["backup", str(dest), "--key-file", str(key)])
    assert (
        result.exit_code == 5
        and "Low backup space" in result.output
        and not dest.exists()
    )


def test_failed_capture_no_partial_file(files, monkeypatch):
    key, dest = files
    monkeypatch.setattr(cli, "compose", lambda *a, **kw: "malformed")
    result = runner.invoke(
        cli.app,
        ["backup", str(dest), "--key-file", str(key)],
        input=secrets.token_urlsafe(32) + "\n",
    )
    assert result.exit_code == 4 and not dest.exists()
