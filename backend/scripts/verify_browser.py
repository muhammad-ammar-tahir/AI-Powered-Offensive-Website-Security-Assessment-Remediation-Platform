"""B6 only. Called after verify_test checks the disposable database identity."""

import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def serve() -> None:
    from tests.config_guard import read_test_config

    config = read_test_config(Path(os.environ["AEGIS_TEST_ENV_FILE"]))
    if any(os.environ.get(k) != v for k, v in config.items()):
        raise RuntimeError("Test environment mismatch")

    import uvicorn
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.api.v1.routers.projects import get_project_service
    from app.core.security import password_hash
    from app.main import app
    from app.models import User
    from app.models.enums import UserRole
    from app.services.projects import ProjectService
    from app.services.scope_validation import ScopeValidationService

    if os.environ["B6_STAGE"] == "initial":
        with Session(create_engine(config["DATABASE_URL"])) as db:
            for role in (UserRole.HEAD, UserRole.DEVELOPER):
                db.add(
                    User(
                        name=f"Fixture {role.value}",
                        role=role,
                        is_active=True,
                        email=f"{role.value}@example.invalid",
                        password_hash=password_hash(os.environ["B6_" + role.name]),
                    )
                )
            db.commit()

    def resolve(host: str) -> list[str]:
        if host != "project.invalid":
            raise OSError("Unexpected fixture hostname")
        return ["93.184.216.34"]

    app.dependency_overrides[get_project_service] = lambda: ProjectService(
        validator=ScopeValidationService(resolver=resolve)
    )
    dist = Path(os.environ["B6_DIST"])
    app.mount("/assets", StaticFiles(directory=dist / "assets"))

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(dist / "index.html")

    uvicorn.run(app, fd=int(os.environ["B6_FD"]), access_log=False, log_level="error")


def stop(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def verify_browser(directory: Path, env: dict[str, str]) -> None:
    from scripts.verify_test import run

    source = ROOT.parent / "frontend"
    work = directory / "browser"
    work.mkdir()
    for name in ("src", "public", "tests/mocks"):
        if (source / name).exists():
            shutil.copytree(source / name, work / name, ignore=shutil.ignore_patterns(".env*"))
    for pattern in (
        "index.html",
        "package*.json",
        "tsconfig*.json",
        "vite.config.*",
        "postcss.config.*",
        "tailwind.config.*",
    ):
        for path in source.glob(pattern):
            shutil.copyfile(path, work / path.name)
    (work / "node_modules").symlink_to(source / "node_modules")
    shutil.copyfile(ROOT.parent / "scripts/b6/application.spec.ts", work / "application.spec.ts")
    ui: dict[str, str] = {
        k: env[k] for k in ("HOME", "PATH", "LANG", "XDG_RUNTIME_DIR") if k in env
    }
    ui.update(CI="true", VITE_DEMO_MODE="false", VITE_API_BASE_URL="/api/v1")
    run("B6 production build", ["npm", "--prefix", str(work), "run", "build"], ui, 120)
    accounts = {f"B6_{role}": secrets.token_hex(24) for role in ("HEAD", "DEVELOPER")}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.listen()
        browser = None
        try:
            for stage in ("initial", "restart"):
                server = subprocess.Popen(
                    [sys.executable, "-m", "scripts.verify_browser"],
                    cwd=ROOT,
                    env={
                        **env,
                        **accounts,
                        "B6_STAGE": stage,
                        "B6_DIST": str(work / "dist"),
                        "B6_FD": str(sock.fileno()),
                    },
                    pass_fds=(sock.fileno(),),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                try:
                    deadline = time.monotonic() + 25
                    while time.monotonic() < deadline:
                        if server.poll() is not None:
                            raise SystemExit(f"FAIL B6 API {stage} startup")
                        conn = HTTPConnection("127.0.0.1", port, timeout=1)
                        try:
                            conn.request("GET", "/ready")
                            if conn.getresponse().status == 200:
                                break
                        except OSError:
                            pass
                        finally:
                            conn.close()
                        time.sleep(0.15)
                    else:
                        raise SystemExit(f"FAIL B6 API {stage} readiness")
                    print(f"PASS B6 API {stage} ready", flush=True)
                    if browser is None:
                        browser = subprocess.Popen(
                            [
                                "node_modules/.bin/playwright",
                                "test",
                                "application.spec.ts",
                                "--workers=1",
                                "--reporter=line",
                                "--timeout=100000",
                            ],
                            cwd=work,
                            env={**ui, **accounts, "B6_ORIGIN": f"http://127.0.0.1:{port}"},
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        deadline = time.monotonic() + 70
                        while not (work / "restart").exists():
                            if browser.poll() is not None or time.monotonic() > deadline:
                                raise SystemExit("FAIL B6 before restart")
                            time.sleep(0.1)
                    else:
                        (work / "ready").touch()
                        if browser.wait(timeout=75) or not (work / "complete").exists():
                            raise SystemExit("FAIL B6 after restart")
                finally:
                    stop(server)
        finally:
            if browser:
                stop(browser)
            evidence = work / "checks"
            if evidence.exists():
                for line in evidence.read_text().splitlines():
                    if line.isascii() and line.replace(" ", "").isalnum() and len(line) < 90:
                        print(line, flush=True)
    print("PASS B6 Chromium 1 passed, 0 skipped", flush=True)


if __name__ == "__main__":
    serve()
