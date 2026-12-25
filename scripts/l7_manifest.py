"""Inventory an already built local candidate. Never source environment files."""

import argparse
import hashlib
import json
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "backend/app",
    "backend/migrations",
    "backend/src",
    "backend/pyproject.toml",
    "backend/uv.lock",
    "backend/README.md",
    "backend/alembic.ini",
    "backend/grants.sql.inc",
    "backend/release-init.sql",
    "backend/scripts/first_head.py",
    "backend/scripts/recovery.py",
    "backend/scripts/verify_audit_release.py",
    "backend/scripts/verify_packages.py",
    "cli/src",
    "cli/pyproject.toml",
    "cli/uv.lock",
    "cli/README.md",
    "frontend/src",
    "frontend/public/favicon.svg",
    "frontend/tests/mocks",
    "frontend/index.html",
    "frontend/package*.json",
    "frontend/tsconfig*.json",
    "frontend/vite.config.ts",
    "scripts/package.py",
    "scripts/check-installed.cjs",
    "docs/P6_RISKS.csv",
    "Dockerfile.release",
    "Dockerfile.release.dockerignore",
    "compose.release.yaml",
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def inventory(folder):
    files = sorted(
        git("ls-files", "-co", "--exclude-standard", "--", *FILES).splitlines()
    )
    if not files or any(
        (ROOT / x).is_symlink() or Path(x).name.startswith(".env") for x in files
    ):
        raise ValueError("Unexpected build inputs")
    inputs = "".join(f"{digest(ROOT / x)}  {x}\n" for x in files)
    versions = {}
    packages = {}
    locks = {}
    for name in ("backend", "cli"):
        path = ROOT / name
        versions[name] = tomllib.loads((path / "pyproject.toml").read_text())[
            "project"
        ]["version"]
        locks[name] = digest(path / "uv.lock")
        packages[name] = sorted(
            [p["name"], p["version"]]
            for p in tomllib.loads((path / "uv.lock").read_text())["package"]
        )
    lock = ROOT / "frontend/package-lock.json"
    locks["frontend"] = digest(lock)
    data = json.loads(lock.read_text())
    versions["frontend"] = data["version"]
    packages["frontend"] = sorted(
        [key, p["version"]] for key, p in data["packages"].items() if key
    )
    version = versions["cli"]
    names = [
        f"aegis-local_{version}-1_amd64.deb",
        f"aegis_management-{version}-py3-none-any.whl",
    ]
    checksums = "".join(f"{digest(folder / name)}  {name}\n" for name in names)
    if checksums != (folder / "SHA256SUMS").read_text():
        raise ValueError("Unexpected package digests")
    deps = json.dumps(packages, sort_keys=True, separators=(",", ":")) + "\n"
    manifest = {
        "format": 1,
        "base": git("rev-parse", "HEAD"),
        "working_tree": True,
        "input_count": len(files),
        "inputs_sha256": hashlib.sha256(inputs.encode()).hexdigest(),
        "versions": versions,
        "locks_sha256": locks,
        "lock_entries": {k: len(v) for k, v in packages.items()},
        "inventory_sha256": hashlib.sha256(deps.encode()).hexdigest(),
        "packages": {n: (folder / n).stat().st_size for n in names},
        "checksums_sha256": hashlib.sha256(checksums.encode()).hexdigest(),
        "signed": False,
    }
    return {
        "SHA256SUMS": checksums,
        "inputs.sha256": inputs,
        "dependencies.json": deps,
        "manifest.json": json.dumps(manifest, indent=2, sort_keys=True) + "\n",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", type=Path)
    parser.add_argument("record", type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    results = inventory(args.packages)
    if args.create:
        args.record.mkdir(mode=0o700)
    for filename, content in results.items():
        target = args.record / filename
        if args.create:
            with target.open("x") as out:
                out.write(content)
        elif target.read_text() != content:
            raise SystemExit(f"FAIL changed candidate {filename}")
    print("PASS candidate inventory")
