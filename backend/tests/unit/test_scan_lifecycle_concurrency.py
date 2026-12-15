import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import password_hash
from app.models import AuthorizedScope, Base, Project, ScanJob, ScanProfile, User
from app.models.enums import (
    ProjectStatus,
    ScanDepth,
    ScanExecutionMode,
    ScanProfileName,
    ScanStatus,
    UserRole,
)
from app.schemas.scans import ScanLaunchRequest
from app.services.projects import url_fingerprint
from app.services.scan_reconciliation import reconcile_stale_scans
from app.services.scan_state import InvalidTransitionError, flush_published_events, transition
from app.services.scans import ScanLaunchService
from app.services.worker_supervisor import ScanWorker
from app.workers.tasks import _execute_scan


@pytest_asyncio.fixture
async def lifecycle_env(
    test_database_url: str,
) -> AsyncGenerator[tuple[async_sessionmaker[AsyncSession], Project, User]]:
    test_schema = f"test_scan_lc_{uuid.uuid4().hex[:12]}"
    sync_engine = create_engine(test_database_url)
    with sync_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{test_schema}"'))
    sync_engine.dispose()

    async_engine = create_async_engine(
        test_database_url,
        execution_options={"schema_translate_map": {None: test_schema}},
    )
    async with async_engine.begin() as conn:
        await conn.execute(text(f'SET search_path TO "{test_schema}"'))
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with session_factory() as db:
        await db.execute(text(f'SET search_path TO "{test_schema}"'))
        user = User(
            email="head-lc@local",
            name="Head LC",
            password_hash=password_hash("StrongPass123!"),
            role=UserRole.HEAD,
        )
        db.add(user)
        await db.flush()

        project = Project(
            name="Lifecycle Target",
            url="https://lifecycle.example.com",
            environment="staging",
            status=ProjectStatus.ACTIVE,
            owner_id=user.id,
        )
        db.add(project)
        await db.flush()

        scope = AuthorizedScope(
            project_id=project.id,
            domains=["lifecycle.example.com"],
            cidrs=[],
            ports=[443],
            paths=["/"],
            allow_private=False,
            revision=1,
            approved=True,
            approved_by=user.id,
            approved_at=datetime.now(UTC),
            approved_url_fingerprint=url_fingerprint(project.url),
        )
        profile = ScanProfile(
            project_id=project.id,
            depth=ScanDepth.BLACKBOX,
            name=ScanProfileName.PASSIVE,
            modules=["httpx", "nuclei"],
            concurrency=4,
            duration_seconds=300,
            rate_limit=20,
        )
        db.add_all([scope, profile])
        await db.commit()

    yield session_factory, project, user

    await async_engine.dispose()
    cleanup_engine = create_engine(test_database_url)
    with cleanup_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
    cleanup_engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_transitions_only_one_succeeds(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
) -> None:
    session_factory, project, user = lifecycle_env

    async with session_factory() as db:
        job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            status=ScanStatus.QUEUED,
            stage="queued",
            progress=0,
        )
        db.add(job)
        await db.commit()
        job_id = job.id

    async def attempt_transition(target: ScanStatus) -> str:
        async with session_factory() as session:
            row = (
                await session.execute(select(ScanJob).where(ScanJob.id == job_id))
            ).scalar_one()
            try:
                await transition(
                    session,
                    row,
                    target,
                    expected_state=ScanStatus.QUEUED,
                    scanner="test",
                )
                await session.commit()
                await flush_published_events(session)
                return f"ok:{target.value}"
            except InvalidTransitionError:
                await session.rollback()
                return f"conflict:{target.value}"

    results = await asyncio.gather(
        attempt_transition(ScanStatus.RUNNING),
        attempt_transition(ScanStatus.ABORTED),
    )
    successes = [r for r in results if r.startswith("ok:")]
    conflicts = [r for r in results if r.startswith("conflict:")]
    assert len(successes) == 1
    assert len(conflicts) == 1


@pytest.mark.asyncio
async def test_celery_down_at_dispatch_marks_job_failed_not_queued(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory, project, user = lifecycle_env

    def broken_delay(_job_id: str) -> None:
        raise RuntimeError("Redis broker connection refused")

    monkeypatch.setattr("app.services.scans.run_scan.delay", broken_delay)

    payload = ScanLaunchRequest(
        depth=ScanDepth.BLACKBOX,
        profile=ScanProfileName.PASSIVE,
        modules=["httpx", "nuclei"],
        concurrency=8,
        durationSeconds=600,
        rateLimit=25,
        acknowledgeRisk=False,
        execution_mode=ScanExecutionMode.ORCHESTRATION_TEST,
    )

    async with session_factory() as db:
        with pytest.raises(HTTPException) as exc_info:
            await ScanLaunchService.launch_scan(
                db,
                project_id=project.id,
                payload=payload,
                confirm_risky_header=None,
                actor=user,
                client_ip="127.0.0.1",
            )
        assert exc_info.value.status_code == 503

    async with session_factory() as db:
        jobs = (
            await db.execute(select(ScanJob).where(ScanJob.project_id == project.id))
        ).scalars().all()
        assert len(jobs) == 1
        job = jobs[0]
        assert job.status == ScanStatus.FAILED
        assert job.dispatch_attempts == 1
        assert job.last_dispatch_error is not None
        assert "Redis broker connection refused" in job.last_dispatch_error
        assert job.modules == ["httpx", "nuclei"]
        assert job.concurrency == 8
        assert job.duration_seconds == 600
        assert job.rate_limit == 25
        assert job.acknowledge_risk is False
        assert job.scope_snapshot is not None
        assert job.config_snapshot is not None


@pytest.mark.asyncio
async def test_worker_exception_transitions_job_to_failed_and_cleans_up(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
) -> None:
    session_factory, project, user = lifecycle_env

    async with session_factory() as db:
        job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            status=ScanStatus.QUEUED,
            stage="queued",
            progress=0,
        )
        db.add(job)
        await db.commit()
        job_id = str(job.id)

    mock_worker = AsyncMock(spec=ScanWorker)
    mock_worker.spawn.side_effect = RuntimeError("Supervisor unreachable")
    mock_worker.cleanup_job.return_value = {"container": "none", "rules": "removed"}

    result = await _execute_scan(
        job_id,
        session_factory=session_factory,
        scan_worker=mock_worker,
        heartbeat_interval=0.05,
    )
    assert result["status"] == "failed"
    mock_worker.cleanup_job.assert_awaited_once_with(job_id, container_id=None)

    async with session_factory() as db:
        refreshed = (
            await db.execute(select(ScanJob).where(ScanJob.id == uuid.UUID(job_id)))
        ).scalar_one()
        assert refreshed.status == ScanStatus.FAILED
        assert refreshed.last_dispatch_error is not None
        assert "Supervisor unreachable" in refreshed.last_dispatch_error


@pytest.mark.asyncio
async def test_cancel_during_running_removes_container_and_rules(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory, project, user = lifecycle_env

    async with session_factory() as db:
        job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            status=ScanStatus.RUNNING,
            stage="recon",
            progress=25,
            started_at=datetime.now(UTC),
            last_heartbeat_at=datetime.now(UTC),
            container_id="ctr-running-123",
        )
        db.add(job)
        await db.commit()
        job_id = job.id

    cleanup_mock = AsyncMock(return_value={"container": "removed", "rules": "removed"})
    monkeypatch.setattr("app.services.scans.ScanWorker.cleanup_job", cleanup_mock)

    async with session_factory() as db:
        aborted = await ScanLaunchService.cancel_scan(
            db,
            job_id=job_id,
            actor=user,
            client_ip="127.0.0.1",
        )
        assert aborted.status == ScanStatus.ABORTED

    cleanup_mock.assert_awaited_once_with(str(job_id), container_id="ctr-running-123")


@pytest.mark.asyncio
async def test_startup_reconciliation_marks_stale_running_job_failed(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
) -> None:
    session_factory, project, user = lifecycle_env

    async with session_factory() as db:
        stale_job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            status=ScanStatus.RUNNING,
            stage="recon",
            progress=40,
            started_at=datetime.now(UTC) - timedelta(minutes=10),
            last_heartbeat_at=datetime.now(UTC) - timedelta(minutes=5),
            container_id="ctr-stale-999",
        )
        db.add(stale_job)
        await db.commit()
        stale_id = stale_job.id

    mock_worker = AsyncMock(spec=ScanWorker)
    mock_worker.cleanup_job.return_value = {"container": "removed", "rules": "removed"}

    reconciled = await reconcile_stale_scans(
        session_factory=session_factory,
        stale_threshold_seconds=60,
        scan_worker=mock_worker,
    )
    assert reconciled == [str(stale_id)]
    mock_worker.cleanup_job.assert_awaited_once_with(
        str(stale_id),
        container_id="ctr-stale-999",
    )

    async with session_factory() as db:
        row = (
            await db.execute(select(ScanJob).where(ScanJob.id == stale_id))
        ).scalar_one()
        assert row.status == ScanStatus.FAILED
        assert row.stage == "stale_timeout"
