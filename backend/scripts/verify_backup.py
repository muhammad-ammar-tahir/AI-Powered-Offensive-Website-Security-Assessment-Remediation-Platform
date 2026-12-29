"""P3 end-to-end drill. No running release, user settings or existing data needed."""

import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import URL, create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Session

from app.services.backup import Rows
from scripts.verify_audit_release import ROOT, disposable_release

LOCAL_TRANSPORT = """
import subprocess,sys,os
from pathlib import Path
import aegis_cli as cli
def local(stack,*args,**options):
    assert args==("exec","-T","backend","python","-m","app.services.backup")
    result=subprocess.run([str(stack.root/"backend/.venv/bin/python"),*args[4:]],
        input=options["payload"],capture_output=True,cwd=stack.root/"backend",timeout=45)
    if result.returncode:
        raise cli.Problem(4,"Local backup denied")
    return result.stdout.decode()
cli.checkout=lambda port:cli.Stack(Path(os.environ["AEGIS_ROOT"]),port)
cli.validate=lambda stack:None
cli.compose=local
cli.app(args=["backup",sys.argv[1],"--key-file",sys.argv[2]])
"""


def seed(url: URL) -> tuple[str, str]:
    from app.core.security import hash_session_token
    from app.models import (
        Finding,
        ImportBatch,
        ImportObservation,
        Project,
        Report,
        ScanProfile,
        User,
        UserSession,
    )
    from app.models.enums import ReportType, Severity, UserRole
    from app.models.scan_job import ScanCleanupTask

    engine = create_engine(url.set(username="postgres"))
    head, dev = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.execute(text("SET LOCAL ROLE aegis_owner"))
        for token, role in [(dev, UserRole.DEVELOPER), (head, UserRole.HEAD)]:
            user = User(
                email=f"{role}@example.invalid",
                role=role,
                name="Synthetic",
                password_hash="disabled",
            )
            db.add(user)
            db.flush()
            db.add(
                UserSession(
                    user_id=user.id,
                    token_hash=hash_session_token(token),
                    expires_at=now + timedelta(hours=1),
                )
            )
        project = Project(name="Synthetic", url="https://fixture.invalid", owner_id=user.id)
        db.add(project)
        db.flush()
        pid = project.id
        db.add(ScanProfile(project_id=pid, concurrency=3))
        finding = Finding(
            project_id=pid,
            title="Synthetic",
            severity=Severity.LOW,
            component="fixture",
            scanner="fixture",
        )
        batch = ImportBatch(
            project_id=pid,
            actor_id=user.id,
            source="fixture",
            source_sha256="a" * 64,
            parser_version="1",
            status="parsed",
            synthetic=True,
            redaction_version=1,
            warnings=[],
            rejected_lines=[],
        )
        db.add_all([finding, batch])
        db.flush()
        db.add(
            ImportObservation(
                batch_id=batch.id,
                ordinal=0,
                project_id=pid,
                finding_id=finding.id,
                kind="issue",
                evidence={"rule": "fixture"},
            )
        )
        for state in ["failed", "queued", "ready"]:
            db.add(
                Report(
                    project_id=pid,
                    type=ReportType.TECHNICAL,
                    title="Synthetic",
                    date_range="all",
                    status=state,
                    updated_at=now - timedelta(minutes=4),
                    request_key=uuid4(),
                    expires_at=now + timedelta(hours=1),
                    artifacts={"json": "omitted-canary"},
                )
            )
        db.add(ScanCleanupTask(job_id=uuid4(), status="pending"))
        db.commit()
    engine.dispose()
    return head, dev


async def diagnostics(head: str, dev: str) -> None:
    from httpx import ASGITransport, AsyncClient

    from app.db.session import AsyncSessionLocal, async_engine
    from app.main import app
    from app.services.audit import AuditService

    async with AsyncSessionLocal() as db:
        await AuditService.event(db, None, "maintenance.fixture", uuid4())
        await AuditService.event(db, None, "maintenance.fixture_review", uuid4())
        await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://local") as client:
        path = "/api/v1/admin/readiness"
        assert (await client.get(path)).status_code == 401
        client.cookies.set("session", dev)
        assert (await client.get(path)).status_code == 403
        client.cookies.set("session", head)
        from types import SimpleNamespace

        with patch(
            "app.api.v1.routers.admin.shutil.disk_usage",
            return_value=SimpleNamespace(total=100, free=1),
        ):
            metrics = (await client.get(path)).json()
            assert metrics["storage_pressure"] and metrics["status"] == "degraded"
            assert metrics["queue_lag_seconds"] >= 240
            assert metrics["cleanup_backlog"] == metrics["failed_reports"] == 1
        with patch("app.api.v1.routers.admin.shutil.disk_usage", side_effect=OSError("canary")):
            failed = await client.get(path)
            assert failed.status_code == 503 and failed.json() == {"status": "unavailable"}
    await async_engine.dispose()
    print(
        "PASS local metrics, 401/403, lag >=240s, one pending cleanup, "
        "one failed report, low space and outage"
    )


async def read_snapshot(url: URL) -> Rows:
    """Use a new connection each time, including after the destination restart."""
    from app.services.audit import AuditService
    from app.services.backup import snapshot

    engine = create_async_engine(url)
    try:
        async with AsyncSession(engine) as db:
            await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            assert await db.scalar(text("SHOW listen_addresses")) == ""
            rows = await snapshot(db, capture=True)
            chain = await AuditService.verify_chain(db)
            assert chain.status == "valid" and chain.checked == len(rows["audit_logs"])
            return rows
    finally:
        await engine.dispose()


def restart_drill(source: Rows, rows: Rows) -> None:
    from app.services.backup import manifest
    from scripts.recovery import load

    start = time.monotonic()
    with TemporaryDirectory(dir="/tmp", prefix="n17_") as directory:
        target = Path(directory)
        with disposable_release(target) as (url, run):
            assert not any(asyncio.run(read_snapshot(url)).values())
            assert asyncio.run(load(url, rows)) == 1
            for stage in ("restored", "restarted"):
                if stage == "restarted":
                    start = time.monotonic()
                    run("pg_ctl", "-w", "-t", "25", "-l", str(target / "log"), "restart")
                actual = asyncio.run(read_snapshot(url))
                assert actual["projects"] == source["projects"]
                assert actual["scan_profiles"] == source["scan_profiles"]
                assert actual["audit_logs"] == source["audit_logs"]
                assert manifest(actual) == manifest(source)
                print(f"PASS {stage} project, profile, audit chain and all tables "
                      f"in {time.monotonic() - start:.3f} seconds")


def verify(work: Path) -> None:
    from app.services.backup import encode, manifest, unpack

    with disposable_release(work) as (url, _):
        os.environ.update(
            DATABASE_URL=url.render_as_string(hide_password=False),
            APP_SECRET_KEY=secrets.token_hex(32),
            LOCAL_REPORT_WORKER="true",
        )
        head, dev = seed(url)
        asyncio.run(diagnostics(head, dev))
        source = asyncio.run(read_snapshot(url))
        assert len(source["projects"]) == 1 and len(source["audit_logs"]) == 2
        key = secrets.token_bytes(32)
        archive = work / "fixture.aegis"
        keyfile = work / "key"
        keyfile.touch(mode=0o600, exist_ok=False)
        keyfile.write_bytes(key)
        cli = ROOT.parent / "cli/.venv/bin/aegis"
        # Only the Docker transport is substituted. Run the production module against
        # the private socket with the exact argv and byte stream chosen by the CLI.
        for token in (dev, head):
            result = subprocess.run(
                [str(cli.parent / "python"), "-c", LOCAL_TRANSPORT, str(archive), str(keyfile)],
                input=token.encode() + b"\n",
                capture_output=True,
                timeout=60,
                env={**os.environ, "AEGIS_ROOT": str(ROOT.parent)},
            )
            if token == dev:
                assert result.returncode == 4 and not archive.exists()
        assert result.returncode == 0
        blob = archive.read_bytes()
        assert json.loads(result.stdout)["sha256"] == hashlib.sha256(blob).hexdigest()
        rows = unpack(blob, key)
        assert source == rows
        # The export receipt is committed after capture and belongs only to the source.
        after = asyncio.run(read_snapshot(url))
        assert len(after["audit_logs"]) == 3
        assert sum(r["action"] == "maintenance.backup_created" for r in after["audit_logs"]) == 1
        assert b"omitted-canary" not in encode(rows) and head.encode() not in encode(rows)
        assert len(rows["import_observations"]) == len(rows["scan_profiles"]) == 1
        assert rows["scan_profiles"][0]["concurrency"] == 3
        assert len(rows["reports"]) == 3
        print("PASS head export, developer denial, no sessions or artifact payloads")
    for flags in (["--dry-run"], []):
        started = time.monotonic()
        result = subprocess.run(
            [str(cli), "restore", str(archive), "--key-file", str(keyfile), *flags],
            cwd=work,
            env={"PATH": os.environ["PATH"], "AEGIS_ROOT": str(ROOT.parent)},
            capture_output=True,
            timeout=120,
        )
        assert result.returncode == 0
        report = json.loads(result.stdout)
        assert report["manifest"] == manifest(rows)
        assert report["sha256"] == hashlib.sha256(blob).hexdigest()
        print("PASS", report["mode"], "wall seconds", round(time.monotonic() - started, 3))
    assert report["evidence_links"] == 1 and report["audit"] == "valid"
    print(
        "PASS",
        len(rows),
        "checksums",
        sum(map(len, rows.values())),
        "records",
        report["seconds"],
        "seconds, SHA256",
        report["sha256"],
    )
    print({k: len(v) for k, v in rows.items() if v})
    restart_drill(source, rows)
    for bad in (blob[:-1], b"AEGIS-P3-2" + blob[10:]):
        archive.write_bytes(bad)
        rejected = subprocess.run(
            [str(cli), "restore", str(archive), "--dry-run", "--key-file", str(keyfile)],
            cwd=work,
            env={"PATH": os.environ["PATH"], "AEGIS_ROOT": str(ROOT.parent)},
            capture_output=True,
            timeout=30,
        )
        assert rejected.returncode == 4 and not rejected.stdout
    print("PASS CLI rejects corrupt and incompatible archives")


if __name__ == "__main__":
    with TemporaryDirectory(dir="/tmp", prefix="p3_") as directory:
        verify(Path(directory))
