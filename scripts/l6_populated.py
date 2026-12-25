"""Disposable Compose analogue of guest checkpoints. Never reboot or install on the host."""

import json
import os
import secrets
import shutil
import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import aegis_cli as cli
from aegis_cli import initialize, updates
from l6_fixture import ROOT, checkpoint


def drill(work, *, candidate_only=False):
    root = work / "root/usr/lib/aegis"
    exe = work / "root/usr/bin/aegis"
    os.environ["AEGIS_ROOT"] = str(root)
    home = initialize.destination()
    if (
        work.parent != Path("/tmp")
        or not work.name.startswith("aegis-l6-")
        or home != work / "data/aegis/release"
        or home.exists()
        or os.getuid() == 0
    ):
        raise SystemExit("Disposable package root required")
    home.parent.chmod(0o700)
    home.mkdir(mode=0o700)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    stack = initialize.prepare(home, root, port)
    cli.validate(stack)
    if not candidate_only:
        plan = updates.verify(work / "verified")
        updates.check_runtime(stack, plan, "previous")
    login = {"email": "head@example.invalid", "password": secrets.token_hex(24)}
    key = work / "recovery"
    key.touch(mode=0o600, exist_ok=False)
    key.write_bytes(secrets.token_bytes(32))
    overlay = work / "offline.json"
    packages = work / "packages"
    libs = packages / "app/.venv/lib/python3.14/site-packages"
    compose = cli.compose

    def cached(active, *args, **kwargs):
        if args[0] != "up":
            return compose(active, *args, **kwargs)
        if libs.exists():
            shutil.rmtree(libs)
        shutil.copytree(root / "backend/deps", libs)
        overlay.write_text(
            json.dumps(
                {
                    "services": {
                        s: {
                            "build": {
                                "network": "none",
                                "additional_contexts": {"packages": str(packages)},
                            }
                        }
                        for s in ("postgres", "backend")
                    }
                }
            )
        )
        return compose(
            active, "-f", str(overlay), "up", "--pull", "never", *args[1:], **kwargs
        )

    def run(*args, token=None):
        result = subprocess.run(
            args, input=token, text=True, check=False, capture_output=True, timeout=300
        )
        if result.returncode:
            raise SystemExit(
                f"FAIL {Path(args[0]).name} {args[1]} exit {result.returncode}"
            )
        return result.stdout

    def ready():
        if cli.readiness(port) != "ready":
            raise SystemExit("FAIL local readiness")
        run(exe, "--port", str(port), "doctor")
        return json.loads(run(exe, "--port", str(port), "status", "--json"))["ok"]

    safe = work / "teardown"
    safe.mkdir()
    shutil.copyfile(root / "compose.release.yaml", safe / "compose.release.yaml")
    cleanup = cli.Stack(safe, port, stack.settings, stack.project)
    try:
        with (
            patch.object(cli, "compose", cached),
            patch.object(initialize, "credentials", return_value=login),
        ):
            initialize.bootstrap(stack)
            cached(
                stack,
                "up",
                "-d",
                "--build",
                "--wait",
                "--wait-timeout",
                "120",
                *cli.CORE,
                timeout=600,
            )
            assert ready()
            proof = checkpoint(exe, port, login, triage=candidate_only)["proof"]
            compose(stack, "stop", *reversed(cli.CORE), timeout=90)
            compose(
                stack,
                "up",
                "-d",
                "--no-build",
                "--wait",
                "--wait-timeout",
                "120",
                *cli.CORE,
                timeout=180,
            )
            assert ready()
            if candidate_only:
                checkpoint(exe, port, login, proof, triage=True)
                print("PASS candidate doctor, triage, report and restart continuity")
                return
            answer = checkpoint(exe, port, login, proof, stage=True)
            run(
                ROOT / "cli/.venv/bin/aegis",
                "--release",
                "--port",
                str(port),
                "update",
                "stage",
                work / "verified",
                "--key-file",
                key,
                token=answer["session"] + "\n",
            )
            print(
                "PASS head-authorized encrypted backup and signed staging", flush=True
            )

            def install():
                run(
                    "dpkg",
                    "--force-not-root",
                    f"--root={work}/root",
                    f"--log={work}/dpkg.log",
                    "--install",
                    updates.current() / "candidate.deb",
                )
                updates.check_runtime(stack, plan, "candidate")

            install()
            updates.activate(SimpleNamespace(obj=port), key)
            assert ready()
            checkpoint(exe, port, login, proof)
            compose(stack, "stop", *reversed(cli.CORE), timeout=90)
            # Keep only this disposable stack's manifest available for teardown.
            run(
                "dpkg",
                "--force-not-root",
                f"--root={work}/root",
                f"--log={work}/dpkg.log",
                "--remove",
                "aegis-local",
            )
            assert not exe.exists() and (updates.current() / "before.aegis").is_file()
            install()
            compose(
                stack,
                "up",
                "-d",
                "--no-build",
                "--wait",
                "--wait-timeout",
                "120",
                *cli.CORE,
                timeout=180,
            )
            assert ready()
            checkpoint(exe, port, login, proof)
            print(
                "PASS populated upgrade and reinstall, unchanged artifacts", flush=True
            )
    finally:
        compose(cleanup, "down", "--volumes", "--timeout", "15", timeout=90)
        print("PASS disposable Compose teardown", flush=True)


if __name__ == "__main__":
    try:
        drill(Path.cwd())
    except (
        cli.Problem,
        OSError,
        AssertionError,
        ValueError,
        subprocess.SubprocessError,
        RuntimeError,
    ) as exc:
        raise SystemExit(
            f"FAIL populated drill {type(exc).__name__} at {exc.__traceback__.tb_next.tb_lineno}"
        ) from None
