"""B6 and O8.8. Called after verify_test checks the disposable database identity."""

import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def serve() -> None:
    from tests.config_guard import read_test_config

    config = read_test_config(Path(os.environ["AEGIS_TEST_ENV_FILE"]))
    if any(os.environ.get(k) != v for k, v in config.items()):
        raise RuntimeError("Test environment mismatch")

    import uvicorn
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from app.api.v1.routers.projects import get_project_service
    from app.core.security import password_hash
    from app.main import app
    from app.models import Project, ScanJob, User
    from app.models.enums import ProjectStatus, ScanExecutionMode, ScanStatus, UserRole
    from app.models.scan_job import ScanCleanupTask
    from app.services.projects import ProjectService
    from app.services.scope_validation import ScopeValidationService
    from app.services.worker_supervisor import offline_evidence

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
            # History only. No launch, broker, worker or target interaction.
            head = db.scalars(select(User).where(User.role == UserRole.HEAD)).one()
            project = Project(
                name="O8 pipeline fixture", url="https://pipeline.invalid",
                owner_id=head.id, status=ProjectStatus.ACTIVE,
            )
            db.add(project)
            db.flush()
            if os.environ.get("R5_FIXTURE"):
                from app.models import ProjectMember

                developer = db.scalars(select(User).where(User.role == UserRole.DEVELOPER)).one()
                project.name = "Synthetic shared"
                db.add(ProjectMember(project_id=project.id, user_id=developer.id))
                db.add(
                    Project(
                        name="Synthetic private",
                        url="https://private.invalid",
                        owner_id=head.id,
                        status=ProjectStatus.ACTIVE,
                    )
                )
                db.commit()
            else:
                now = datetime.now(UTC)
                mode = ScanExecutionMode.ORCHESTRATION_TEST
                job = ScanJob(
                    project_id=project.id,
                    created_by=head.id,
                    execution_mode=mode,
                    status=ScanStatus.COMPLETED,
                    stage="completed",
                    progress=100,
                    started_at=now - timedelta(seconds=1),
                    finished_at=now,
                    result_summary={
                        "mode": mode.value,
                        **offline_evidence(mode),
                        "result_label": "orchestration_test_succeeded",
                        "findings_count": 0,
                    },
                )
                db.add(job)
                db.flush()
                db.add(
                    ScanCleanupTask(job_id=job.id, status="completed", attempts=1, completed_at=now)
                )
                db.commit()

    elif os.environ.get("R5_FIXTURE") and os.environ["B6_STAGE"] == "restart":
        # The guarded R5 database contains exactly one synthetic membership.
        # Revoke it while the API is offline. Advance only the evidence clock,
        # leaving session and export validity independent of evidence expiry.
        from app.models import ProjectMember
        from app.services import evidence

        with Session(create_engine(config["DATABASE_URL"])) as db:
            member = db.scalars(
                select(ProjectMember)
                .join(Project, Project.id == ProjectMember.project_id)
                .join(User, User.id == ProjectMember.user_id)
                .where(Project.name == "Synthetic shared")
                .where(User.email == "developer@example.invalid")
            ).one()
            db.delete(member)
            db.commit()
        expired_at = datetime.now(UTC) + timedelta(days=31)
        evidence.now = lambda: expired_at

    def resolve(host: str) -> list[str]:
        if host != "project.invalid":
            raise OSError("Unexpected fixture hostname")
        return ["93.184.216.34"]

    app.dependency_overrides[get_project_service] = lambda: ProjectService(
        validator=ScopeValidationService(resolver=resolve)
    )

    uvicorn.run(app, fd=int(os.environ["B6_FD"]), access_log=False, log_level="error")


def stop(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def verify_browser(directory: Path, env: dict[str, str], *, reports: bool = False) -> None:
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
    if reports:
        env = {**env,"R5_FIXTURE":"1","LOCAL_REPORT_WORKER":"true"}
        ui["R5_CLI"] = str(ROOT.parent / "cli/.venv/bin/aegis")
        ui["VITE_RELEASE"]="true"
        ui["VITE_WS_URL"]=""
    shutil.copyfile(ROOT.parent / "scripts/b6/reports.ts", work / "reports.ts")
    ui.update(CI="true", VITE_DEMO_MODE="false", VITE_API_BASE_URL="/api/v1")
    phase = "R5" if reports else "B6"
    run(f"{phase} production build", ["npm", "--prefix", str(work), "run", "build"], ui, 120)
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
                            raise SystemExit(f"FAIL {phase} API {stage} startup")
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
                        raise SystemExit(f"FAIL {phase} API {stage} readiness")
                    print(f"PASS {phase} API {stage} ready", flush=True)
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
                        deadline = time.monotonic() + (100 if reports else 70)
                        while not (work / "restart").exists():
                            if browser.poll() is not None or time.monotonic() > deadline:
                                raise SystemExit(f"FAIL {phase} before restart")
                            time.sleep(0.1)
                    else:
                        (work / "ready").touch()
                        if browser.wait(timeout=75) or not (work / "complete").exists():
                            raise SystemExit(f"FAIL {phase} after restart")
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
    print(f"PASS {phase} Chromium 1 passed, 0 skipped", flush=True)


if __name__ == "__main__":
    serve()
