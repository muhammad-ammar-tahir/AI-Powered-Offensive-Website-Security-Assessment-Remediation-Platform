"""Inspect offline wheels and a non-demo Vite build without reading local env files."""

import csv
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]


def check_risks(path: Path) -> None:
    """Block package acceptance on unresolved serious risks or an incomplete register."""
    required = {f"P6-{number:02}" for number in range(1, 16)}
    seen: set[str] = set()
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != [
            "id",
            "severity",
            "state",
            "module",
            "impact",
            "fix",
            "evidence",
            "reviewer",
        ]:
            raise ValueError("Invalid review columns")
        for row in reader:
            if None in row or not all(value and value.strip() for value in row.values()):
                raise ValueError("Incomplete review entry")
            key = row["id"]
            if not re.fullmatch(r"P6-[0-9]{2,}", key) or key in seen:
                raise ValueError("Invalid review identifier")
            seen.add(key)
            if row["severity"] not in {"low", "medium", "high", "critical"} or row["state"] not in {
                "open",
                "controlled",
                "fixed",
            }:
                raise ValueError("Invalid review classification")
            if row["severity"] in {"high", "critical"} and row["state"] == "open":
                raise ValueError(f"Release blocked by {key}")
    if not required <= seen:
        raise ValueError("Required review entries missing")


def _failure_reason(output: bytes) -> str:
    """Only emit fixed labels. Child output may include credentials or control codes."""
    data = output.lower()
    for fragment, reason in (
        (b"no interpreter found", "No interpreter found for the requested Python"),
        (b"failed to query python", "Could not query the selected Python interpreter"),
        (b"failed to parse", "Could not parse a build input"),
        (b"readme file", "Check the declared README"),
        (b"no such file or directory", "Required file or directory missing"),
        (b"permission denied", "Permission denied"),
        (b"no space left on device", "No space left on device"),
        (b"not found in the cache", "Required dependency missing from offline cache"),
        (b"network connectivity is disabled", "Dependency unavailable offline"),
        (b"no solution found", "Build requirements could not be resolved"),
        (b"missing locked dependency", "Missing locked dependency"),
        (b"installed dependency differs", "Installed dependency differs from lock"),
        (b"error ts", "TypeScript compilation error"),
        (b"could not resolve", "Unresolved build input"),
    ):
        if fragment in data:
            return reason
    return "Unclassified build error. Reproduce privately with synthetic inputs"


class BuildFailure(RuntimeError):
    """A fixed-label diagnostic safe to display without a traceback."""


def _run_build(folder: Path, args: tuple[str, ...], env: dict[str, str], marker: bytes) -> None:
    stage = {
        "uv": {"cli": "cli wheel", "backend": "backend wheel"}.get(folder.name, "package wheel"),
        "node": "frontend lock metadata",
        "npm": "frontend production build",
    }.get(args[0] if args else "")
    if stage is None:
        raise BuildFailure("Unsupported package build command")
    print(f"BEGIN packages / {stage}", flush=True)
    try:
        result = subprocess.run(args, cwd=folder, env=env, capture_output=True, timeout=150)
    except subprocess.TimeoutExpired:
        raise BuildFailure(f"{stage} timed out after 150s") from None
    except FileNotFoundError as exc:
        raise BuildFailure(
            f"{stage} executable or working directory missing (errno {exc.errno})"
        ) from None
    except OSError as exc:
        raise BuildFailure(f"{stage} launch failed (errno {exc.errno})") from None
    output = result.stdout + result.stderr
    if marker in output:
        raise BuildFailure(f"{stage} emitted a private marker (exit {result.returncode})")
    if result.returncode:
        raise BuildFailure(f"{stage} failed (exit {result.returncode}): {_failure_reason(output)}")


def inspect_packages(work: Path, *, wheel_only: bool = False) -> None:
    check_risks(ROOT / "docs/P6_RISKS.csv")
    print("PASS P6 risk policy")
    marker = secrets.token_hex(32)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "UV_CACHE_DIR") if k in os.environ}
    env.update(
        SOURCE_DATE_EPOCH=os.environ.get("SOURCE_DATE_EPOCH", "1704067200"),
        # The temporary tree has no .venv and intentionally omits the caller's XDG paths.
        # Use the synced interpreter directly, just as scripts/package.py does.
        UV_PYTHON=sys.executable,
        UV_OFFLINE="1",
        APP_SECRET_KEY=marker,
        AI_API_KEY=marker,
        VITE_DEMO_MODE="false",
        VITE_RELEASE="true",
        VITE_API_BASE_URL="/api/v1",
        VITE_WS_URL="",
    )
    accounts = re.findall(
        r"email: '([^']+)'", (ROOT / "frontend/src/mocks/demo-data.ts").read_text()
    )
    assert len(accounts) >= 2
    denied = [s.encode() for s in [marker, "devpassword", "head@local", "dev@local", *accounts[:2]]]

    def inspect(name: str, data: bytes) -> None:
        if any(value in data for value in denied) or ".env" in name or "seed_dev" in name:
            raise RuntimeError(f"Sensitive content in {name}")

    def run(folder: Path, *args: str) -> None:
        _run_build(folder, args, env, marker.encode())

    for name in ("cli",) if wheel_only else ("cli", "backend", "frontend"):
        src = ROOT / name
        folder = work / name
        for item in (src / "src").rglob("*"):
            if item.is_symlink():
                raise ValueError("Unexpected source symlink")
            if item.suffix in {".py", ".tsx", ".ts", ".css"} and item.is_file():
                target = folder / item.relative_to(src)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(item, target)
        (folder / ".env").write_text("APP_SECRET_KEY=" + marker)
        if name == "frontend":
            (folder / "public").mkdir()
            shutil.copyfile(src / "public/favicon.svg", folder / "public/favicon.svg")
            shutil.copytree(src / "tests/mocks", folder / "tests/mocks")
            run(src, "node", str(ROOT / "scripts/check-installed.cjs"))
            shutil.copytree(
                src / "node_modules",
                folder / "node_modules",
                symlinks=True,
                ignore=shutil.ignore_patterns(".tmp", ".vite", ".vite-temp"),
            )
            for pattern in ("package*.json", "index.html", "tsconfig*.json", "vite.config.ts"):
                for item in src.glob(pattern):
                    shutil.copyfile(item, folder / item.name)
            run(folder, "npm", "run", "build")
            files = [p for p in (folder / "dist").rglob("*") if p.is_file()]
            assert files
            for item in files:
                inspect(item.name, item.read_bytes())
            print(
                "PASS frontend", len(files), "files", sum(p.stat().st_size for p in files), "bytes"
            )
        else:
            for filename in ("pyproject.toml", "README.md", "uv.lock"):
                shutil.copyfile(src / filename, folder / filename)
            run(folder, "uv", "build", "--offline", "--wheel")
            (wheel,) = (folder / "dist").glob("*.whl")
            with ZipFile(wheel) as package:
                for member in package.namelist():
                    inspect(member, package.read(member))
                if name == "backend":
                    assert "backend/__init__.py" in package.namelist()
                    assert not any(
                        member.startswith(("app/", "migrations/", "dashboard/"))
                        for member in package.namelist()
                    )
            label = "backend placeholder" if name == "backend" else name
            print("PASS", label, "wheel", wheel.stat().st_size, "bytes")


def main() -> None:
    try:
        with TemporaryDirectory(dir="/tmp") as temp:
            inspect_packages(Path(temp))
    except BuildFailure as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
