"""Non-root checkpoints inside a marked disposable guest. Never install packages or reboot."""

import argparse
import getpass
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from aegis_cli import Problem, Stack, checkout, updates
from aegis_cli.backup import private
from aegis_cli.initialize import destination, storage, write
from l6_fixture import ROOT, checkpoint

GUEST = Path("/etc/aegis-l6-disposable")
BASE = Path("/usr/lib/aegis")
CLI = Path("/usr/bin/aegis")
PHASES = ("clean", "populate", "rebooted", "upgraded", "removed", "reinstalled")
FORMATS = {"kali": "deb", "debian": "deb", "ubuntu": "deb", "fedora": "rpm"}


def require(condition, message):
    if not condition:
        raise SystemExit("FAIL " + message)


def command(*args, token=None):
    result = subprocess.run(
        args,
        input=token or "",
        text=True,
        capture_output=True,
        check=False,
        timeout=1300,
    )
    require(
        result.returncode == 0,
        f"{Path(args[0]).name} {args[1]} exit {result.returncode}",
    )
    return result.stdout.strip()


def guest():
    info = GUEST.lstat()
    require(
        stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
        "untrusted guest marker",
    )
    run = str(UUID(GUEST.read_text().strip()))
    require(
        os.getuid() != 0 and platform.machine() == "x86_64",
        "requires non-root amd64 guest",
    )
    vm = command("systemd-detect-virt", "--vm")
    require(
        subprocess.run(
            ["systemd-detect-virt", "--container"],
            capture_output=True,
            check=False,
            timeout=5,
        ).returncode
        == 1,
        "container",
    )
    release = platform.freedesktop_os_release()
    require(release["ID"] in FORMATS, "unlisted distribution")
    machine = hashlib.sha256(Path("/etc/machine-id").read_bytes()).hexdigest()
    return {
        "id": run,
        "machine": machine,
        "os": release["ID"],
        "version": release["VERSION_ID"],
        "arch": platform.machine(),
        "vm": vm,
    }


def transition(state, phase, identity, boot):
    require(state["guest"] == identity, "different guest or release")
    require(state["next"] == phase, "out-of-order checkpoint")
    require(
        (state["boot"] != boot) == (phase == "rebooted"),
        "unexpected or missing guest reboot",
    )


def native(plan, role):
    version = plan[role]
    require(shutil.which("aegis") == str(CLI), "wrong CLI owner")
    if plan["format"] == "deb":
        data = command(
            "dpkg-query", "-W", "-f=${Status} ${Version} ${Architecture}", "aegis-local"
        )
        require(data == f"install ok installed {version}-1 amd64", "dpkg identity")
    else:
        data = command(
            "rpm", "-q", "--queryformat", "%{VERSION}-%{RELEASE} %{ARCH}", "aegis-local"
        )
        require(data == f"{version}-1 x86_64", "RPM identity")
    require(command(CLI, "--version") == f"aegis {version}", "installed CLI")
    updates.check_runtime(Stack(BASE, 8765), plan, role)


def absence(fmt):
    require(
        not shutil.which("aegis") and not BASE.exists() and not CLI.exists(),
        "package files still present",
    )
    if fmt == "rpm":
        require(
            "aegis-local"
            not in command("rpm", "-qa", "--queryformat", "%{NAME}\\n").splitlines(),
            "RPM present",
        )
    else:
        rows = command(
            "dpkg-query", "-W", "-f=${Package} ${db:Status-Status}\\n"
        ).splitlines()
        require(
            not any(
                row.startswith("aegis-local ") and row != "aegis-local config-files"
                for row in rows
            ),
            "DEB present",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=PHASES)
    phase = parser.parse_args().phase
    require(
        __debug__ and sys.stdin.isatty(), "use an interactive private guest console"
    )
    identity = guest()
    boot = str(UUID(Path("/proc/sys/kernel/random/boot_id").read_text().strip()))
    for name in (
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "AEGIS_PORT",
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
    ):
        os.environ.pop(name, None)
    os.environ["AEGIS_ROOT"] = str(BASE)
    os.umask(0o077)
    work = Path.home() / ".aegis-l6"
    bundle = Path("/opt/aegis-l6/pair")
    key = Path.home() / ".aegis-l6-key"
    fmt = FORMATS[identity["os"]]
    if phase == "clean":
        absence(fmt)
        require(
            not destination().exists() and not work.exists(),
            "previous installation or state",
        )
        require(
            not command("docker", "--host", "unix:///var/run/docker.sock", "ps", "-aq"),
            "nonempty container inventory",
        )
        require(
            not command(
                "docker", "--host", "unix:///var/run/docker.sock", "volume", "ls", "-q"
            ),
            "nonempty volume inventory",
        )
        require(len(private(key, 32)) == 32, "invalid recovery key")
        work.mkdir(mode=0o700)
        state = {
            "guest": identity,
            "boot": boot,
            "next": phase,
            "manifest": updates.digest(bundle / "release.json"),
        }
    else:
        state = json.loads(private(work / "state.json", 8192))
    transition(state, phase, identity, boot)
    require(
        state["manifest"] == updates.digest(bundle / "release.json"),
        "changed release pair",
    )
    with TemporaryDirectory(dir=work) as tmp:
        plan = updates.verify(Path(tmp), bundle)
    require(plan["format"] == fmt, "wrong native package format")
    if phase == "removed":
        absence(fmt)
    elif phase != "clean":
        native(plan, "previous" if phase in ("populate", "rebooted") else "candidate")
    if phase == "populate":
        command(CLI, "preflight")
        # The native CLI owns both hidden password prompts. Never save the login.
        subprocess.run([CLI, "init"], check=True, timeout=1300)
        command(CLI, "init")
    if phase != "clean":
        stack = checkout(8765)
        require(stack.project and stack.settings, "managed release required")
        storage(stack.project, required=True)
        settings = updates.digest(stack.settings)
        if phase == "populate":
            state.update(project=stack.project, settings=settings)
        require(
            state["project"] == stack.project and settings == state["settings"],
            "installation changed",
        )
        if phase in ("upgraded", "removed", "reinstalled"):
            require(
                updates.digest(updates.current() / "before.aegis") == state["backup"],
                "lost recovery archive",
            )
    if phase not in ("clean", "removed"):
        if phase == "upgraded":
            command(CLI, "update", "activate", "--key-file", key)
            require("healthy" in command(CLI, "update", "status"), "update not healthy")
        else:
            command(CLI, "start")
        command(CLI, "doctor")
        require(json.loads(command(CLI, "status", "--json"))["ok"], "readiness")
        require(
            command(CLI, "dashboard") == "http://127.0.0.1:8765/dashboard",
            "headless URL",
        )
        updates.compatible(stack, plan)
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            login = {
                "email": "head@example.invalid",
                "password": getpass.getpass("Synthetic head password: "),
            }
        result = checkpoint(
            CLI, 8765, login, state.get("proof"), stage=phase == "rebooted"
        )
        state["browser"] = result["browser"]
        state["proof"] = result["proof"]
        if phase == "rebooted":
            command(
                ROOT / "cli/.venv/bin/aegis",
                "--release",
                "update",
                "stage",
                bundle,
                "--key-file",
                key,
                token=result["session"] + "\n",
            )
            state["backup"] = updates.digest(updates.current() / "before.aegis")
        if phase == "upgraded":
            require(
                "Preview only" in command(CLI, "uninstall", "--preview"),
                "removal preview",
            )
        if phase in ("populate", "upgraded", "reinstalled"):
            command(CLI, "stop")
    state.update(boot=boot, next=(*PHASES, "done")[PHASES.index(phase) + 1])
    evidence = {k: identity[k] for k in ("os", "version", "arch", "vm")}
    evidence.update(
        phase=phase,
        python=command("python3.14", "-V"),
        docker=command("docker", "--version"),
        compose=command("docker", "compose", "version", "--short"),
        packages=plan["sha256"],
        schema=plan["schema"],
    )
    if "proof" in state:
        evidence["browser"] = state["browser"]
        evidence["continuity"] = hashlib.sha256(
            json.dumps(state["proof"], sort_keys=True).encode()
        ).hexdigest()
    write(work / (phase + ".json"), json.dumps(evidence))
    with TemporaryDirectory(dir=work) as tmp:
        path = Path(tmp) / "state"
        write(path, json.dumps(state))
        path.replace(work / "state.json")
    updates.sync(work)
    print("PASS", phase, "next checkpoint", state["next"])


if __name__ == "__main__":
    try:
        main()
    except (
        Problem,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
        getpass.GetPassWarning,
    ):
        raise SystemExit(
            "FAIL guest prerequisites or verification. Preserve the private state and inspect the failed step."
        ) from None
