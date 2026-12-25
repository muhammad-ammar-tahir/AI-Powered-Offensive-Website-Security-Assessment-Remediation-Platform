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
from app.models.scan_job import ScanCleanupTask
from app.repositories.scans import ScanRepository
from app.schemas.scans import ScanLaunchRequest
from app.services.job_lifecycle_lock import JobLifecycleBusyError, acquire_job_lifecycle_lock
from app.services.projects import url_fingerprint
from app.services.scan_cleanup import process_pending_cleanup
from app.services.scan_reconciliation import reconcile_stale_scans
from app.services.scan_state import InvalidTransitionError, flush_published_events, transition
from app.services.scans import ScanLaunchService
from app.services.worker_supervisor import (
    ContainerSpawnRequest,
    LocalPipelineSupervisor,
    ScanWorker,
)
from app.workers.tasks import _execute_scan
from tests.job_fixtures import bind_fixture_job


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
            max_concurrency=8,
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
            concurrency=8,
            duration_seconds=600,
            rate_limit=25,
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
        raise ConnectionRefusedError("fixture-only connection details")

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
        assert "fixture-only" not in exc_info.value.detail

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
            execution_mode=ScanExecutionMode.ORCHESTRATION_TEST,
            stage="queued",
            progress=0,
        )
        await bind_fixture_job(db, project, job)
        db.add(job)
        await db.commit()
        job_id = str(job.id)

    mock_worker = AsyncMock(spec=LocalPipelineSupervisor)
    mock_worker.spawn.side_effect = RuntimeError("Supervisor unreachable: private fixture detail")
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
        assert "private fixture detail" not in str(refreshed.result_summary)
        assert "private fixture detail" not in refreshed.last_dispatch_error
        assert "private fixture detail" not in result["error"]
        unknown = await db.get(ScanCleanupTask, refreshed.id)
        assert unknown and unknown.status == "pending" and unknown.container_id is None
        assert await process_pending_cleanup(db, scan_worker=mock_worker) == "retry_scheduled"
        assert unknown.last_error == "resource_identity_unverified"
        mock_worker.cleanup_job.assert_awaited_once()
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

        from app.models.scan_job import ScanCleanupTask

        obligation = await db.get(ScanCleanupTask, job_id)
        assert obligation is not None and obligation.status == "completed"
        assert obligation.attempts == 1 and obligation.completed_at is not None
        await ScanLaunchService.cancel_scan(db, job_id=job_id, actor=user, client_ip="127.0.0.1")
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
        record = await db.get(ScanCleanupTask, stale_id)
        assert record and record.status == "completed" and record.attempts == 1
        assert row.stage == "stale_timeout"


async def queued_fixture(
    factory: async_sessionmaker[AsyncSession], project: Project, user: User,
) -> uuid.UUID:
    async with factory() as db:
        job = ScanJob(
            project_id=project.id, created_by=user.id, depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE, status=ScanStatus.QUEUED, stage="queued",
            progress=0, execution_mode=ScanExecutionMode.ORCHESTRATION_TEST,
            config_snapshot={"execution_path": "fake_supervisor"},
        )
        await bind_fixture_job(db, project, job)
        db.add(job)
        await db.commit()
        return job.id


@pytest.mark.asyncio
async def test_cancel_before_claim_and_rollback_isolation(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
) -> None:
    factory, project, user = lifecycle_env
    a = await queued_fixture(factory, project, user)
    b = await queued_fixture(factory, project, user)
    read, resume = asyncio.Event(), asyncio.Event()

    async def stale_claim() -> None:
        async with factory() as claimant:
            queued = await claimant.get(ScanJob, b)
            assert queued and queued.status == ScanStatus.QUEUED
            read.set()
            await resume.wait()
            with pytest.raises(InvalidTransitionError):
                await transition(claimant, queued, ScanStatus.RUNNING, worker_id="late")
            await claimant.rollback()

    async with (
        asyncio.timeout(10), asyncio.TaskGroup() as group,
        factory() as first, factory() as other,
    ):
        group.create_task(stale_claim())
        await read.wait()
        row = await first.get(ScanJob, a)
        assert row
        await transition(first, row, ScanStatus.RUNNING, worker_id="rolled-back")
        with pytest.raises(JobLifecycleBusyError):
            await acquire_job_lifecycle_lock(other, str(a))
        await other.rollback()
        await ScanLaunchService.cancel_scan(other, job_id=b, actor=user, client_ip="127.0.0.1")
        resume.set()
        await first.rollback()
        await acquire_job_lifecycle_lock(other, str(a))
        assert await other.get(ScanCleanupTask, a) is None
        await other.rollback()

    fake = AsyncMock(spec=LocalPipelineSupervisor)
    result = await _execute_scan(str(b), session_factory=factory, scan_worker=fake)
    assert result["status"] == "aborted"
    fake.spawn.assert_not_awaited()
    async with factory() as db:
        record = await db.get(ScanCleanupTask, b)
        assert record and record.status == "completed" and record.container_id is None


@pytest.mark.asyncio
@pytest.mark.parametrize("lost_ack", [False, True])
async def test_cancel_during_handoff_and_stale_completion(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User], lost_ack: bool,
) -> None:
    factory, project, user = lifecycle_env
    key = await queued_fixture(factory, project, user)
    entered, deliver = asyncio.Event(), asyncio.Event()
    removing, finish = asyncio.Event(), asyncio.Event()

    class PausedFixture(LocalPipelineSupervisor):
        spawns = 0
        attempts = 0

        async def spawn(self, spec: ContainerSpawnRequest) -> dict[str, str]:
            self.spawns += 1
            reply = await super().spawn(spec)
            entered.set()
            await deliver.wait()
            return reply

        async def cleanup_job(
            self, job_id: str, *, container_id: str | None = None,
        ) -> dict[str, str]:
            self.attempts += 1
            removing.set()
            await finish.wait()
            if lost_ack and self.attempts == 1:
                return {}
            return await super().cleanup_job(job_id, container_id=container_id)

    fake = PausedFixture()
    async with asyncio.timeout(10), asyncio.TaskGroup() as group:
        worker = group.create_task(
            _execute_scan(str(key), session_factory=factory, scan_worker=fake)
        )
        await entered.wait()
        duplicate = await _execute_scan(str(key), session_factory=factory, scan_worker=fake)
        assert duplicate["status"] == "running" and fake.spawns == 1
        async with factory() as stale, factory() as cancel:
            running = await stale.get(ScanJob, key)
            assert running and running.status == ScanStatus.RUNNING
            aborted = await ScanLaunchService.cancel_scan(
                cancel, job_id=key, actor=user, client_ip="127.0.0.1",
            )
            frozen = (
                aborted.updated_at, aborted.finished_at, aborted.progress, aborted.result_summary,
            )
            record = await cancel.get(ScanCleanupTask, key)
            assert record and record.status == "pending" and record.container_id is None
            with pytest.raises(ValueError, match="ownership"):
                await ScanRepository.record_fixture_handoff(
                    stale, key, "wrong-owner", f"fixture-{key}", released=False,
                )
            await stale.commit()
            with pytest.raises(InvalidTransitionError):
                await transition(stale, running, ScanStatus.COMPLETED, worker_id=running.worker_id)
            await stale.rollback()
        deliver.set()
        await removing.wait()
        async with factory() as db:
            late = await db.get(ScanCleanupTask, key)
            assert late and late.status == "pending" and late.container_id == f"fixture-{key}"
        finish.set()
    assert worker.result()["status"] == "aborted"
    async with factory() as db:
        saved = await db.get(ScanJob, key)
        assert saved and saved.status == ScanStatus.ABORTED and saved.container_id is None
        assert (saved.updated_at, saved.finished_at, saved.progress, saved.result_summary) == frozen
        task = await db.get(ScanCleanupTask, key)
        assert task
        if lost_ack:
            assert task.status == "pending" and task.container_id == f"fixture-{key}"
            http = AsyncMock(spec=ScanWorker)
            assert await process_pending_cleanup(db, scan_worker=http) == "retry_scheduled"
            http.cleanup_job.assert_not_called()
            await db.rollback()
            task = await db.get(ScanCleanupTask, key)
            assert task
            assert await process_pending_cleanup(db, scan_worker=fake) == "completed"
            await db.commit()
        assert task.status == "completed" and task.completed_at


@pytest.mark.asyncio
async def test_periodic_cleanup_recovers_dead_worker_and_restart(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
) -> None:
    from app.api.v1.routers.scans import _job_responses
    from app.workers import tasks

    factory, project, user = lifecycle_env
    stale = datetime.now(UTC) - timedelta(minutes=10)
    async with factory() as db:
        job = ScanJob(
            project_id=project.id, created_by=user.id, depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE, status=ScanStatus.RUNNING, stage="running",
            worker_id="dead", started_at=stale, last_heartbeat_at=stale,
        )
        db.add(job)
        await db.commit()
        key = job.id

    worker = AsyncMock(spec=ScanWorker)
    worker.cleanup_job.side_effect = TimeoutError("sensitive fixture detail")
    assert await tasks.cleanup_tick(factory, worker) == 1
    worker.cleanup_job.assert_awaited_once_with(str(key), container_id=None)
    assert await tasks.cleanup_tick(factory, worker) == 0
    async with factory() as db:
        task = await db.get(ScanCleanupTask, key)
        assert task and task.status == "pending" and task.last_error == "cleanup_timeout"
        assert task.next_attempt_at == task.updated_at + timedelta(seconds=30)
        task.next_attempt_at = stale
        await db.commit()

    restarted = AsyncMock(spec=ScanWorker)
    restarted.cleanup_job.return_value = {"container": "not_found", "rules": "removed"}
    assert await tasks.cleanup_tick(factory, restarted) == 1
    async with factory() as db:
        task = await db.get(ScanCleanupTask, key)
        saved = await db.get(ScanJob, key)
        assert task and saved and saved.status == ScanStatus.FAILED
        assert task.status == "pending" and task.attempts == 2
        assert task.next_attempt_at == task.updated_at + timedelta(seconds=60)
        response, = await _job_responses(db, [saved])
        assert response.cleanup_attempts == 2
        assert "sensitive fixture detail" not in response.model_dump_json()
        task.next_attempt_at = stale
        await db.commit()

    restarted.cleanup_job.return_value = {
        "container": "not_found", "rules": "removed", "verified_job_id": str(key),
    }
    assert await tasks.cleanup_tick(factory, restarted) == 1
    assert await tasks.cleanup_tick(factory, restarted) == 0
    async with factory() as db:
        done = await db.get(ScanCleanupTask, key)
        assert done and done.status == "completed" and done.attempts == 3
        assert done.next_attempt_at is None and done.last_error is None
    assert restarted.cleanup_job.await_count == 2


@pytest.mark.asyncio
async def test_cleanup_tick_bounded_concurrent_and_interrupted(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
) -> None:
    from app.workers import tasks
    from app.workers.celery_app import celery_app

    schedule = celery_app.conf.beat_schedule["cleanup-due"]
    assert schedule["task"] == tasks.cleanup_due.name
    assert 0 < schedule["options"]["expires"] < schedule["schedule"]
    factory, _, _ = lifecycle_env
    async with factory() as db:
        db.add_all([
            ScanCleanupTask(job_id=uuid.uuid4(), container_id=f"mock-{i}", status="pending")
            for i in range(tasks.CLEANUP_BATCH_SIZE + 2)
        ])
        await db.commit()

    entered = asyncio.Event()
    paused = AsyncMock(spec=ScanWorker)

    async def stop(key: str, *, container_id: str) -> dict[str, str]:
        entered.set()
        await asyncio.Event().wait()
        raise AssertionError("interrupted worker resumed")

    paused.cleanup_job.side_effect = stop
    other = AsyncMock(spec=ScanWorker)
    other.cleanup_job.return_value = {"container": "removed", "rules": "removed"}
    async with asyncio.timeout(10), asyncio.TaskGroup() as group:
        lost = group.create_task(tasks.cleanup_tick(factory, paused))
        await entered.wait()
        assert await tasks.cleanup_tick(factory, other) == tasks.CLEANUP_BATCH_SIZE
        assert await tasks.cleanup_tick(factory, other) == 1
        assert await tasks.cleanup_tick(factory, other) == 0
        lost.cancel()
    assert await tasks.cleanup_tick(factory, other) == 1
    assert other.cleanup_job.await_args == paused.cleanup_job.await_args
    assert await tasks.cleanup_tick(factory, other) == 0


def test_cleanup_schedule_invokes_consumer(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.workers import tasks
    from app.workers.celery_app import celery_app

    consumer = AsyncMock(return_value=0)
    monkeypatch.setattr(tasks, "cleanup_tick", consumer)
    name = celery_app.conf.beat_schedule["cleanup-due"]["task"]
    celery_app.tasks[name].apply(throw=True)
    consumer.assert_awaited_once()


@pytest.mark.asyncio
async def test_recovery_heartbeat_and_two_reconcilers(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import Mock

    from app.models import ScanEvent
    from app.services import scan_reconciliation, scan_state

    factory, project, user = lifecycle_env
    clock = Mock(wraps=datetime)
    now = datetime.now(UTC)
    clock.now.return_value = now
    monkeypatch.setattr(scan_reconciliation, "datetime", clock)
    publish = AsyncMock()
    monkeypatch.setattr(scan_state, "default_redis_publisher", publish)
    stale = now - timedelta(minutes=5)
    async with factory() as db:
        jobs = [
            ScanJob(
                project_id=project.id, created_by=user.id, status=ScanStatus.RUNNING,
                worker_id=owner, started_at=stale, last_heartbeat_at=stamp,
            )
            for owner, stamp in [
                ("alive", stale), ("dead", stale), ("boundary", now - timedelta(seconds=120)),
            ]
        ]
        db.add_all(jobs)
        await db.commit()
        alive, dead, boundary = [job.id for job in jobs]

    barrier = asyncio.Barrier(2)
    heartbeat = asyncio.Event()
    writer = asyncio.Lock()

    async def pause(db: AsyncSession, job_id: str, *, wait: bool = False) -> None:
        if job_id == str(alive):
            async with writer:
                if not heartbeat.is_set():
                    async with factory() as fresh:
                        assert await ScanRepository.record_heartbeat(fresh, alive, "alive")
                        await fresh.commit()
                    heartbeat.set()
        elif job_id == str(dead):
            await barrier.wait()
        await acquire_job_lifecycle_lock(db, job_id, wait=wait)

    monkeypatch.setattr(scan_state, "acquire_job_lifecycle_lock", pause)
    async with asyncio.timeout(10):
        results = await asyncio.gather(*(
            reconcile_stale_scans(session_factory=factory, defer_cleanup=True) for _ in range(2)
        ))
    assert heartbeat.is_set()
    assert sorted(results) == [[], [str(dead)]]
    publish.assert_awaited_once()
    async with factory() as db:
        for key in (alive, boundary):
            healthy = await db.get(ScanJob, key)
            assert healthy and healthy.status == ScanStatus.RUNNING
        events = list(await db.scalars(select(ScanEvent)))
        assert len(events) == 1 and events[0].job_id == dead
        assert publish.await_args is not None
        assert str(events[0].event_id) in publish.await_args.args[1]
        task = await db.get(ScanCleanupTask, dead)
        assert task and task.status == "pending"


@pytest.mark.asyncio
async def test_recovery_dispatch_outage_and_abandoned_cleanup(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import Mock, patch

    from app.api.v1.routers.scans import _job_responses
    from app.models import AuditLog, ScanEvent
    from app.services import scan_reconciliation
    from app.workers import tasks

    factory, project, user = lifecycle_env
    now = datetime.now(UTC)
    clock = Mock(wraps=datetime)
    clock.now.return_value = now
    monkeypatch.setattr(scan_reconciliation, "datetime", clock)
    broker = Mock(side_effect=ConnectionError("broker unavailable"))
    monkeypatch.setattr(tasks.run_scan, "delay", broker)
    fake = AsyncMock(spec=ScanWorker)
    fake.cleanup_job.side_effect = TimeoutError("private")
    # Broker outage after the enqueue intent committed, followed by process
    # interruption before the dispatch failure could be recorded.
    async with factory() as dispatch:
        with (
            patch("app.services.scans.transition", side_effect=asyncio.CancelledError),
            pytest.raises(asyncio.CancelledError),
        ):
            await ScanLaunchService.launch_scan(
                dispatch, project_id=project.id, actor=user, client_ip="127.0.0.1",
                confirm_risky_header=None,
                payload=ScanLaunchRequest(
                    depth=ScanDepth.BLACKBOX, profile=ScanProfileName.PASSIVE,
                    modules=["httpx"], concurrency=1, durationSeconds=300, rateLimit=10,
                    execution_mode=ScanExecutionMode.SIMULATION, acknowledgeRisk=False,
                ),
            )
    async with factory() as db:
        lost = (await db.scalars(select(ScanJob))).one()
        broker.assert_called_once_with(str(lost.id))
        broker.reset_mock()
        finished = ScanJob(
            project_id=project.id, created_by=user.id, status=ScanStatus.ABORTED,
            finished_at=now, container_id="mock-abandoned",
        )
        active = ScanJob(
            project_id=project.id, created_by=user.id, status=ScanStatus.RUNNING,
            worker_id="healthy", started_at=now, last_heartbeat_at=now,
        )
        db.add_all([finished, active])
        await db.flush()
        orphan = uuid.uuid4()
        for key in [finished.id, active.id, orphan]:
            db.add(ScanCleanupTask(job_id=key, status="awaiting_terminal"))
        await db.commit()
        await tasks.cleanup_tick(factory, fake)
        await db.refresh(lost)
        assert lost.stage == "queued"
        await db.commit()

    # No tick while the broker is down. Resume in new sessions with a fresh client.
    clock.now.return_value = now + timedelta(minutes=16)
    monkeypatch.setattr("app.repositories.scans.datetime", clock)
    async with factory() as db:
        still_waiting = await db.get(ScanCleanupTask, active.id)
        assert still_waiting and still_waiting.status == "awaiting_terminal"
        assert await ScanRepository.record_heartbeat(db, active.id, "healthy")
        await db.commit()
    async with factory() as db:
        fresh = ScanJob(
            project_id=project.id, created_by=user.id, dispatch_attempts=1,
            created_at=clock.now.return_value, updated_at=clock.now.return_value,
        )
        db.add(fresh)
        await db.commit()
    restarted = AsyncMock(spec=ScanWorker)
    restarted.cleanup_job.side_effect = TimeoutError("private")
    for _ in range(2):
        await tasks.cleanup_tick(factory, restarted)
    broker.assert_not_called()
    async with factory() as db:
        current = await db.get(ScanJob, active.id)
        assert current and current.status == ScanStatus.RUNNING
        review = await db.get(ScanJob, lost.id)
        assert review and review.status == ScanStatus.QUEUED and review.stage == "dispatch_review"
        assert review.dispatch_attempts == 1
        recent = await db.get(ScanJob, fresh.id)
        assert recent and recent.stage == "queued"
        assert not list(await db.scalars(select(ScanEvent).where(ScanEvent.job_id == lost.id)))
        logs = list(await db.scalars(select(AuditLog).where(AuditLog.target == str(lost.id))))
        assert sorted(log.action for log in logs) == ["scan.dispatch_review", "scan.started"]
        for key in (finished.id, orphan):
            row = await db.get(ScanCleanupTask, key)
            assert row and row.status == "pending" and row.completed_at is None
        response, = await _job_responses(db, [finished])
        assert response.cleanup_status == "pending" and response.cleanup_attempts == 1
    fake.cleanup_job.assert_awaited_once_with(str(finished.id), container_id="mock-abandoned")
    result = await _execute_scan(str(lost.id), session_factory=factory)
    assert result["status"] == "conflict"


@pytest.mark.asyncio
async def test_recovery_is_bounded_and_skips_busy_claim(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
) -> None:
    factory, project, user = lifecycle_env
    old = datetime.now(UTC) - timedelta(hours=1)
    async with factory() as db:
        jobs = [
            ScanJob(
                project_id=project.id, created_by=user.id, dispatch_attempts=1,
                created_at=old, updated_at=old + timedelta(seconds=i),
            ) for i in range(4)
        ]
        db.add_all(jobs)
        db.add_all([
            ScanCleanupTask(job_id=uuid.uuid4(), status="awaiting_terminal")
            for _ in range(4)
        ])
        await db.commit()

    async with asyncio.timeout(10), factory() as claimant:
        row = await claimant.get(ScanJob, jobs[0].id)
        assert row
        await transition(
            claimant, row, ScanStatus.RUNNING, worker_id="owner", publisher=AsyncMock(),
        )
        await reconcile_stale_scans(session_factory=factory, defer_cleanup=True, limit=2)
        await claimant.commit()
        await flush_published_events(claimant)

    async with factory() as db:
        reviews = list(await db.scalars(select(ScanJob).where(ScanJob.stage == "dispatch_review")))
        assert [job.id for job in reviews] == [jobs[1].id]
        due = list(await db.scalars(
            select(ScanCleanupTask).where(ScanCleanupTask.status == "pending")
        ))
        assert len(due) == 2
        winner = await db.get(ScanJob, jobs[0].id)
        assert winner and winner.status == ScanStatus.RUNNING


@pytest.mark.asyncio
@pytest.mark.parametrize("change,reason", [
    ("paused", "project_inactive"),
    ("revision", "approval_changed"),
    ("fingerprint", "approval_changed"),
    ("consent", "consent_stale"),
    ("demoted", "role_revoked"),
    ("limit", "limit_reduced"),
    ("expired", "budget_expired"),
])
async def test_revocation_stops_delivery(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
    monkeypatch: pytest.MonkeyPatch, change: str, reason: str,
) -> None:
    from unittest.mock import Mock

    from app.models import AuditLog
    from app.services import projects

    factory, project, user = lifecycle_env
    queue = Mock()
    blocked = Mock(side_effect=AssertionError("external activity"))
    monkeypatch.setattr("app.services.scans.run_scan.delay", queue)
    monkeypatch.setattr("app.services.scan_state.default_redis_publisher", AsyncMock())
    monkeypatch.setattr("app.services.worker_supervisor.docker.from_env", blocked)
    monkeypatch.setattr("httpx.AsyncClient.request", blocked)
    monkeypatch.setattr("socket.getaddrinfo", blocked)
    request = ScanLaunchRequest(
        depth=ScanDepth.DEEP, profile=ScanProfileName.ACTIVE, modules=["httpx"],
        concurrency=3, durationSeconds=300, rateLimit=10, acknowledgeRisk=True,
        execution_mode=ScanExecutionMode.ORCHESTRATION_TEST,
    )
    async with factory() as db:
        job = await ScanLaunchService.launch_scan(
            db, project_id=project.id, actor=user, client_ip="127.0.0.1",
            payload=request, confirm_risky_header="yes",
        )
        key = job.id
    queue.assert_called_once_with(str(key))
    async with factory() as db:
        scope = (await db.scalars(select(AuthorizedScope))).one()
        profile = (await db.scalars(select(ScanProfile))).one()
        if change == "paused":
            (await db.scalars(select(Project))).one().status = ProjectStatus.PAUSED
        elif change == "revision":
            scope.revision += 1
        elif change == "fingerprint":
            scope.approved_url_fingerprint = "0" * 64
        elif change == "consent":
            profile.updated_at += timedelta(seconds=1)
        elif change == "demoted":
            (await db.scalars(select(User))).one().role = UserRole.DEVELOPER
        elif change == "expired":
            clock = Mock(wraps=datetime)
            clock.now.return_value = job.created_at + timedelta(seconds=301)
            monkeypatch.setattr(projects, "datetime", clock)
        else:
            profile.concurrency = 1
        await db.commit()
    fake = AsyncMock(spec=LocalPipelineSupervisor)
    result = await _execute_scan(str(key), session_factory=factory, scan_worker=fake)
    fake.spawn.assert_not_called()
    fake.cleanup_job.assert_not_called()
    blocked.assert_not_called()
    assert result["status"] == "aborted"
    async with factory() as db:
        saved = await db.get(ScanJob, key)
        assert saved and saved.stage == "authorization_revoked"
        assert await db.get(ScanCleanupTask, key)
        denied = (await db.scalars(select(AuditLog).where(AuditLog.action == "scan.denied"))).one()
        assert denied.details and denied.details["reason"] == reason
    if change == "limit":
        async with factory() as db:
            with pytest.raises(HTTPException) as exc:
                await ScanLaunchService.launch_scan(
                    db, project_id=project.id, actor=user, client_ip="127.0.0.1",
                    payload=request, confirm_risky_header="yes",
                )
            assert exc.value.status_code == 409
        assert queue.call_count == 1


@pytest.mark.asyncio
async def test_revoked_during_handoff_cleans_up_without_completion(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, project, user = lifecycle_env
    key = await queued_fixture(factory, project, user)
    monkeypatch.setattr("app.services.scan_state.default_redis_publisher", AsyncMock())

    class PausingSupervisor(LocalPipelineSupervisor):
        async def spawn(self, spec: ContainerSpawnRequest) -> dict[str, str]:
            reply = await super().spawn(spec)
            async with factory() as db:
                (await db.scalars(select(Project))).one().status = ProjectStatus.PAUSED
                await db.commit()
            return reply

    fake = PausingSupervisor()
    result = await _execute_scan(str(key), session_factory=factory, scan_worker=fake)
    assert result["status"] == "aborted"
    async with factory() as db:
        stopped = await db.get(ScanJob, key)
        assert stopped and stopped.stage == "authorization_revoked"
        assert stopped.result_summary is None
        record = await db.get(ScanCleanupTask, key)
        assert record and record.status == "completed"


@pytest.mark.asyncio
async def test_reduced_aggregate_limit_does_not_displace_running_owner(
    lifecycle_env: tuple[async_sessionmaker[AsyncSession], Project, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, project, user = lifecycle_env
    monkeypatch.setattr("app.services.scan_state.default_redis_publisher", AsyncMock())
    first = await queued_fixture(factory, project, user)
    next_job = await queued_fixture(factory, project, user)
    async with factory() as db:
        active = await db.get(ScanJob, first)
        assert active
        await transition(db, active, ScanStatus.RUNNING, worker_id="current")
        await db.commit()
        await flush_published_events(db)
        profile = (await db.scalars(select(ScanProfile))).one()
        profile.concurrency = 1
        await db.commit()
    fake = AsyncMock(spec=LocalPipelineSupervisor)
    result = await _execute_scan(str(next_job), session_factory=factory, scan_worker=fake)
    assert result["status"] == "aborted"
    fake.spawn.assert_not_called()
    async with factory() as db:
        retained = await db.get(ScanJob, first)
        assert retained and retained.status == ScanStatus.RUNNING
