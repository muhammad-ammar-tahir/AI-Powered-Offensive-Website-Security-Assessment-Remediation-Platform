"""Offline amd64 package targets. Run with Python 3.14 from the trusted checkout."""

import argparse
import csv
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from scripts.verify_packages import BuildFailure, inspect_packages

VERSION = tomllib.loads((ROOT / "cli/pyproject.toml").read_text())["project"]["version"]
EPOCH = int(os.environ.get("SOURCE_DATE_EPOCH", "1704067200"))
PYTHON = """#!/bin/sh
set -eu
python=/usr/bin/python3.14
if [ ! -x "$python" ]; then python=/usr/local/bin/python3.14; fi
if [ ! -x "$python" ]; then echo 'AEGIS requires Python 3.14' >&2; exit 3; fi
"""


def run(*args, cwd=None):
    subprocess.run(args, cwd=cwd, check=True, timeout=240)


def put(path, data, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    path.chmod(0o755 if executable else 0o644)


def safe(path):
    return not any(
        part.startswith((".env", ".git"))
        or part
        in {
            "__pycache__",
            "node_modules",
            ".cache",
            ".pytest_cache",
            ".ruff_cache",
            "evidence",
            "uploads",
            "seed_dev.py",
            "direct_url.json",
        }
        or part.endswith((".log", ".db", ".sqlite", ".sqlite3", ".pyc", ".pyo"))
        for part in path.parts
    )


def stage(work, wheel, desktop):
    tree = work / "payload"
    root = tree / "usr/lib/aegis"
    for name in ("cli", "backend"):
        folder = work / name
        run(
            "uv",
            "sync",
            "--locked",
            "--offline",
            "--no-dev",
            "--no-install-project",
            "--link-mode",
            "copy",
            cwd=folder,
        )
        shutil.copytree(
            folder / ".venv/lib/python3.14/site-packages",
            root / name / "deps",
            symlinks=True,
        )
        # uv records hashes of temporary console wrappers outside site-packages.
        # The native payload ships no such wrappers. Keep only installed members.
        for record in (root / name / "deps").glob("*.dist-info/RECORD"):
            with record.open(newline="") as stream:
                rows = sorted(
                    row for row in csv.reader(stream) if not row[0].startswith("../")
                )
            with record.open("w", newline="") as stream:
                csv.writer(stream).writerows(rows)
    with ZipFile(wheel) as archive:
        for item in archive.namelist():
            if (
                not safe(Path(item))
                or Path(item).is_absolute()
                or ".." in Path(item).parts
            ):
                raise ValueError("Unexpected wheel member")
        archive.extractall(root / "cli/deps")
    # Ship exactly the prebuilt dashboard. Never ship the development tree.
    shutil.copytree(work / "frontend/dist", root / "dashboard")
    docker = (ROOT / "Dockerfile.release").read_text()
    prefix = "FROM python:3.14-slim AS packages"
    if (
        prefix not in docker
        or docker.count("COPY --from=dashboard /ui/dist ./dashboard") != 1
    ):
        raise ValueError("Review release Dockerfile before packaging")
    put(
        root / "Dockerfile.release",
        docker[docker.index(prefix) :].replace(
            "COPY --from=dashboard /ui/dist ./dashboard", "COPY dashboard ./dashboard"
        ),
    )
    put(
        root / "Dockerfile.release.dockerignore",
        (ROOT / "Dockerfile.release.dockerignore").read_text() + "\n!dashboard/**\n",
    )
    files = [
        "compose.release.yaml",
        "frontend/package-lock.json",
        "backend/README.md",
        "backend/pyproject.toml",
        "backend/uv.lock",
        "backend/alembic.ini",
        "backend/grants.sql.inc",
        "backend/release-init.sql",
        "backend/scripts/first_head.py",
        "backend/scripts/recovery.py",
        "backend/scripts/verify_audit_release.py",
    ]
    for folder in ("backend/app", "backend/src", "backend/migrations"):
        files.extend(str(p.relative_to(ROOT)) for p in (ROOT / folder).rglob("*.py"))
    for name in files:
        src = ROOT / name
        if src.resolve() != src or not safe(Path(name)):
            raise ValueError("Unexpected release input")
        put(root / name, src.read_text())
    put(
        tree / "usr/bin/aegis",
        PYTHON
        + """
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../lib/aegis" && pwd -P)
export AEGIS_ROOT="$root"
exec "$python" -IB -c 'import os,sys
sys.path.insert(0, os.environ["AEGIS_ROOT"] + "/cli/deps")
from aegis_cli import app
app(args=["--release", *sys.argv[1:]], prog_name="aegis")' "$@"
""",
        True,
    )
    # A fixed interpreter shim for the existing first-head and recovery commands.
    put(
        root / "backend/.venv/bin/python",
        PYTHON
        + """
base=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd -P)
export PYTHONPATH="$base:$base/deps" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
exec "$python" "$@"
""",
        True,
    )
    if desktop:
        put(
            tree / "usr/share/applications/aegis.desktop",
            """[Desktop Entry]
Type=Application
Name=AEGIS
Exec=/usr/bin/aegis --release dashboard
Terminal=false
Categories=Utility;
""",
        )
    for path in tree.rglob("*"):
        if path.is_symlink() or not safe(path.relative_to(tree)):
            raise ValueError(f"Unsafe package member {path.relative_to(tree)}")
        if path.is_file():
            if str(work).encode() in path.read_bytes():
                raise ValueError(f"Build path in {path.name}")
            path.chmod(0o755 if path.name in ("aegis", "python") else 0o644)
        else:
            path.chmod(0o755)
        os.utime(path, (EPOCH, EPOCH))
    return tree


def verify_runtime(tree, *, negative=False):
    """Recreate the release image's /app from the actual native payload."""
    payload = tree / "usr/lib/aegis"
    backend = payload / "backend"
    for base, dashboard in (
        (ROOT, "COPY --from=dashboard /ui/dist ./dashboard"),
        (payload, "COPY dashboard ./dashboard"),
    ):
        runtime = (
            (base / "Dockerfile.release")
            .read_text()
            .split("FROM python:3.14-slim AS runtime\n")[-1]
        )
        required = {
            "WORKDIR /app",
            "COPY --from=packages /app/.venv/lib/python3.14/site-packages/ /usr/local/lib/python3.14/site-packages/",
            "COPY backend/app ./app",
            "COPY backend/migrations ./migrations",
            "COPY backend/alembic.ini .",
            "USER 10001:10001",
            dashboard,
        }
        if not required.issubset(runtime.splitlines()) or not any(
            line.startswith("CMD ")
            and "python -m app.release_policy && exec python -m uvicorn app.release:app "
            in line
            for line in runtime.splitlines()
        ):
            raise SystemExit("Release runtime recipe differs from the reviewed layout")

    with TemporaryDirectory(dir=tree.parent) as tmp:
        layout = Path(tmp)
        for name in ("app", "migrations"):
            for src in (ROOT / "backend" / name).rglob("*.py"):
                if not (backend / src.relative_to(ROOT / "backend")).is_file():
                    raise SystemExit("Incomplete native backend payload")
            shutil.copytree(backend / name, layout / name)
        shutil.copyfile(backend / "alembic.ini", layout / "alembic.ini")
        shutil.copytree(payload / "dashboard", layout / "dashboard")

        def probe():
            return subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-S",
                    ROOT / "scripts/check_runtime.py",
                    backend / "deps",
                ],
                cwd=layout,
                env={"HOME": tmp, "LANG": "C.UTF-8"},
                capture_output=True,
                check=False,
                timeout=60,
            ).returncode

        if probe() != 0:
            raise SystemExit("Offline release runtime verification failed")
        print("PASS staged app.release:app, offline Alembic head, dashboard and assets")
        if negative:
            (layout / "app/release.py").unlink()
            if probe() != 3:
                raise SystemExit("Missing entry point regression check failed")
            print("PASS disposable copy without app/release.py rejected")


def deb(work, tree):
    put(
        tree / "DEBIAN/control",
        f"""Package: aegis-local
Version: {VERSION}-1
Architecture: amd64
Maintainer: AEGIS maintainers <maintainers@example.invalid>
Depends: python3.14, libc6 (>= 2.28)
Description: AEGIS local management CLI and compiled dashboard runtime
 Local evidence management with optional Docker Compose services.
""",
    )
    artifact = work / f"aegis-local_{VERSION}-1_amd64.deb"
    run(
        "dpkg-deb",
        "--root-owner-group",
        "-Zgzip",
        "-z3",
        "--threads-max=1",
        "--build",
        tree,
        artifact,
    )
    return artifact


def rpm(work):
    spec = work / "aegis.spec"
    put(
        spec,
        f"""%global _buildhost reproducible.local
%global use_source_date_epoch_as_buildtime 1
%global _binary_payload w6.gzdio
%global __os_install_post %{{nil}}
%global _build_id_links none
Name: aegis-local
Version: {VERSION}
Release: 1
Summary: AEGIS local management CLI and compiled dashboard runtime
License: LicenseRef-AEGIS
ExclusiveArch: x86_64
AutoReqProv: no
Requires: python3.14, glibc >= 2.28
%description
Local evidence management with optional Docker Compose services.
%install
mkdir -p "%{{buildroot}}"
cp -a "%{{_topdir}}/payload/usr" "%{{buildroot}}/"
%files
%defattr(-,root,root,-)
/usr/bin/aegis
/usr/lib/aegis
"""
        + (
            "/usr/share/applications/aegis.desktop\n"
            if (work / "payload/usr/share").exists()
            else ""
        ),
    )
    run("rpmbuild", "--define", f"_topdir {work}", "-bb", spec, cwd=work)
    (result,) = (work / "RPMS/x86_64").glob("*.rpm")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=["wheel", "deb", "rpm", "all", "check"])
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", VERSION) or platform.machine() != "x86_64":
        raise SystemExit("Expected a numeric release and amd64 builder")
    os.umask(0o022)
    with TemporaryDirectory(prefix="aegis-build-", dir="/tmp") as temp:
        work = Path(temp)
        cache = os.environ.get("UV_CACHE_DIR", str(Path.home() / ".cache/uv"))
        path = os.environ["PATH"]
        os.environ.clear()
        os.environ.update(
            PATH=path,
            HOME=str(work),
            LANG="C.UTF-8",
            TZ="UTC",
            UV_CACHE_DIR=cache,
            UV_OFFLINE="1",
            UV_PYTHON=sys.executable,
            SOURCE_DATE_EPOCH=str(EPOCH),
        )
        inspect_packages(work, wheel_only=args.target == "wheel")
        (wheel,) = (work / "cli/dist").glob("*.whl")
        artifacts = [wheel]
        if args.target != "wheel":
            tree = stage(work, wheel, args.desktop)
            verify_runtime(tree, negative=args.target == "check")
            if args.target == "check":
                return
            if args.target in ("all", "rpm"):
                artifacts.append(rpm(work))
            if args.target in ("all", "deb"):
                artifacts.append(deb(work, tree))
        args.output.mkdir(parents=True, exist_ok=True)
        for file in artifacts:
            with (args.output / file.name).open("xb") as dest, file.open("rb") as src:
                shutil.copyfileobj(src, dest)
            print(hashlib.sha256(file.read_bytes()).hexdigest(), file.name)


if __name__ == "__main__":
    try:
        main()
    except BuildFailure as exc:
        raise SystemExit(str(exc)) from None
