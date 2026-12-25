"""Use generated keys, local native packages and a disposable package root only."""

import base64
import hashlib
import json
import secrets
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

import aegis_cli as cli
from aegis_cli import initialize, updates

runner = CliRunner()
SCHEMA = "c32bb1a980dc"


def run(*args):
    subprocess.run(args, check=True, capture_output=True, timeout=15)


@pytest.fixture(scope="module")
def signing(tmp_path_factory):
    key = tmp_path_factory.mktemp("signing") / "private.pem"
    run(
        "openssl",
        "genpkey",
        "-algorithm",
        "RSA",
        "-pkeyopt",
        "rsa_keygen_bits:2048",
        "-out",
        key,
    )
    yield key
    key.unlink()


def package(bundle, role, version):
    tree = bundle / role
    control = tree / "DEBIAN/control"
    control.parent.mkdir(parents=True)
    control.parent.chmod(0o755)  # dpkg control directory, even under CI umask 077
    control.write_text(f"""Package: aegis-local
Version: {version}-1
Architecture: amd64
Maintainer: Fixture <fixture@example.invalid>
Description: Disposable local fixture
""")
    metadata = (
        tree / f"usr/lib/aegis/cli/deps/aegis_management-{version}.dist-info/METADATA"
    )
    metadata.parent.mkdir(parents=True)
    metadata.write_text(f"Name: aegis-management\nVersion: {version}\n")
    dest = bundle / (role + ".deb")
    run("dpkg-deb", "--build", tree, dest)
    return hashlib.sha256(dest.read_bytes()).hexdigest()


@pytest.fixture
def setup(tmp_path, monkeypatch, signing):
    if not shutil.which("dpkg-deb") or not shutil.which("dpkg"):
        pytest.skip("requires disposable Debian package tools")
    bundle = tmp_path / "signed pair"
    tree = tmp_path / "alternate-root"
    (tree / "var/lib/dpkg").mkdir(parents=True)
    root = tree / "usr/lib/aegis"

    def dpkg(*args):
        run(
            "dpkg",
            "--force-not-root",
            f"--root={tree}",
            f"--log={tmp_path}/dpkg.log",
            *args,
        )

    def install(role):
        source = updates.current() if updates.current().exists() else bundle
        dpkg("--install", source / (role + ".deb"))

    plan = {
        "format": "deb",
        "schema": SCHEMA,
        "previous": "0.2.0",
        "candidate": "0.2.1",
    }
    plan["sha256"] = {
        role: package(bundle, role, plan[role]) for role in ("previous", "candidate")
    }

    plan["runtime"] = {
        role: updates.fingerprint(bundle / role / "usr/lib/aegis")
        for role in ("previous", "candidate")
    }

    def sign():
        manifest = bundle / "release.json"
        manifest.write_text(json.dumps(plan))
        run(
            "openssl",
            "dgst",
            "-sha256",
            "-sign",
            signing,
            "-out",
            bundle / "release.sig",
            manifest,
        )

    sign()
    install("previous")
    config = tmp_path / "config"
    (config / "aegis").mkdir(parents=True)
    pub = config / "aegis/release.pem"
    run("openssl", "pkey", "-in", signing, "-pubout", "-out", pub)
    pub.chmod(0o600)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("AEGIS_ROOT", str(root))
    monkeypatch.delenv("AEGIS_PORT", raising=False)
    home = initialize.destination()
    home.mkdir(parents=True)
    home.parent.chmod(0o700)
    home.chmod(0o700)
    stack = initialize.prepare(home, root, 8765)
    initialize.write(
        home / "initialized", json.loads((home / "installation.json").read_text())["id"]
    )
    key = tmp_path / "recovery"
    key.touch(mode=0o600)
    key.write_bytes(secrets.token_bytes(32))
    token = secrets.token_urlsafe(32)
    blob = b"AEGIS-P3-1\0" + secrets.token_bytes(75)
    sim = SimpleNamespace(
        schema=SCHEMA, ready=True, stops=0, starts=0, captures=0, interrupt=False
    )

    def compose(active, *args, **kwargs):
        assert active == stack
        if args[:3] == ("exec", "-T", "postgres"):
            assert args[-1] == "SELECT version_num FROM public.alembic_version;"
            return sim.schema
        if args[:3] == ("exec", "-T", "backend"):
            assert kwargs["payload"] == key.read_bytes() + token.encode()
            sim.captures += 1
            return base64.b64encode(blob).decode()
        if args == ("stop", "backend"):
            sim.stops += 1
            return ""
        assert args[0] == "up" and args[-1] == "backend" and "--no-deps" in args
        sim.starts += 1
        if sim.interrupt:
            raise KeyboardInterrupt
        return ""

    def verify(archive, key_file, mode):
        assert archive.read_bytes() == blob and key_file == key and mode == "dry-run"
        return {"manifest": {"revision": SCHEMA}}

    monkeypatch.setattr(cli, "validate", lambda s: None)
    monkeypatch.setattr(cli, "compose", compose)
    monkeypatch.setattr(updates, "storage", lambda p, required: None)
    monkeypatch.setattr(updates, "recover", verify)
    monkeypatch.setattr(cli, "services", lambda s: dict.fromkeys(cli.CORE, "running"))
    monkeypatch.setattr(
        cli, "readiness", lambda port: "ready" if sim.ready else "degraded"
    )
    monkeypatch.setattr(cli, "release_policy", lambda *a, **kw: None)

    def invoke(action):
        args = ["--release", "update", action]
        if action == "stage":
            args.append(str(bundle))
        if action != "status":
            args.extend(["--key-file", str(key)])
        result = runner.invoke(
            cli.app, args, input=token + "\n", catch_exceptions=False
        )
        assert token not in result.output
        return result

    return SimpleNamespace(**locals())


@pytest.mark.parametrize(
    "case",
    ["signature", "package", "wrong-version", "schema", "downgrade", "missing-pin"],
)
def test_denied_before_backup(setup, case):
    s = setup
    if case == "signature":
        (s.bundle / "release.sig").write_bytes(secrets.token_bytes(256))
    elif case == "package":
        (s.bundle / "candidate.deb").write_bytes(b"changed")
    elif case == "schema":
        s.sim.schema = "newer"
    elif case == "missing-pin":
        s.pub.unlink()
    else:
        s.plan["candidate"] = "0.2.2" if case == "wrong-version" else "0.1.9"
        s.sign()
    result = s.invoke("stage")
    assert result.exit_code == 4
    assert s.sim.starts == s.sim.captures == 0 and not updates.current().exists()


def test_interruption_and_retry(setup):
    s = setup
    assert s.invoke("stage").exit_code == 0
    assert s.invoke("stage").exit_code == 4
    assert s.invoke("activate").exit_code == 4
    s.install("candidate")
    s.sim.interrupt = True
    assert s.invoke("activate").exit_code != 0
    assert "activating" in s.invoke("status").output
    assert runner.invoke(cli.app, ["--release", "start"]).exit_code == 4
    s.sim.interrupt = False
    assert s.invoke("activate").exit_code == 0
    assert "healthy" in s.invoke("status").output
    assert s.sim.captures == 1


def test_failed_health_rollback_and_removal(setup):
    s = setup
    settings = (s.home / ".env.release").read_bytes()
    assert s.invoke("stage").exit_code == 0
    s.install("candidate")
    s.sim.ready = False
    assert s.invoke("activate").exit_code == 5
    assert "failed" in s.invoke("status").output
    assert s.sim.stops == 1
    assert s.invoke("rollback").exit_code == 4
    s.sim.schema = "changed"
    assert "Incompatible" in s.invoke("rollback").output
    assert s.sim.starts == 1
    s.sim.schema = SCHEMA
    s.install("previous")
    s.sim.ready = True
    assert s.invoke("rollback").exit_code == 0
    assert "rolled-back" in s.invoke("status").output
    preview = runner.invoke(cli.app, ["uninstall"])
    assert preview.exit_code == 0 and "Preserve" in preview.output
    archive = updates.current() / "before.aegis"
    assert archive.stat().st_mode & 0o777 == 0o600
    s.dpkg("--remove", "aegis-local")
    assert not s.root.exists()
    s.install("previous")
    assert cli.checkout(8765) == s.stack
    assert (s.home / ".env.release").read_bytes() == settings
    assert archive.read_bytes() == s.blob
    assert "0.2.0" in s.invoke("status").output


@pytest.mark.parametrize("name", ["before.aegis", "candidate.deb", "release.sig"])
def test_recheck_after_stage(setup, name):
    s = setup
    assert s.invoke("stage").exit_code == 0
    s.install("candidate")
    (updates.current() / name).write_bytes(b"corrupt")
    assert s.invoke("activate").exit_code == 4
    assert s.sim.starts == 0


def test_incomplete_installation_does_not_start(setup):
    s = setup
    assert s.invoke("stage").exit_code == 0
    s.install("candidate")
    (s.root / "unexpected").write_bytes(b"unexpected")
    assert s.invoke("activate").exit_code == 4
    assert s.sim.starts == 0


def test_failed_backup_prevents_handoff(setup, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError

    monkeypatch.setattr(updates, "recover", fail)
    assert setup.invoke("stage").exit_code == 4
    assert not updates.current().exists()
    assert setup.sim.starts == 0


def test_failed_capability_policy(setup, monkeypatch):
    def refuse(*args, **kwargs):
        raise cli.Problem(5, "Unsafe")

    s = setup
    assert s.invoke("stage").exit_code == 0
    s.install("candidate")
    monkeypatch.setattr(cli, "release_policy", refuse)
    assert s.invoke("activate").exit_code == 5
    assert "failed" in s.invoke("status").output
    assert s.sim.stops == 1


def test_preview_never_executes_removal(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("no subprocess expected")

    monkeypatch.setattr(subprocess, "run", unexpected)
    for args in (["uninstall"], ["uninstall", "--preview"]):
        preview = runner.invoke(cli.app, args)
        assert preview.exit_code == 0 and "Preview only" in preview.output
    assert runner.invoke(cli.app, ["uninstall", "--purge"]).exit_code == 2
