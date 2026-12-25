import asyncio
import json
import os
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
import redis.asyncio as aioredis
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base, Project, ScanEvent, ScanJob
from app.models.enums import (
    ProjectStatus,
    ScanDepth,
    ScanExecutionMode,
    ScanProfileName,
    ScanStatus,
)
from app.repositories.scans import ScanRepository
from app.services.scan_state import (
    InvalidTransitionError,
    emit_scan_log,
    flush_published_events,
    scan_channel,
    transition,
)


@pytest_asyncio.fixture
async def scan_state_db(
    test_database_url: str,
) -> AsyncGenerator[tuple[AsyncSession, Project]]:
    database_url = test_database_url
    test_schema = f"test_scan_state_{uuid.uuid4().hex[:12]}"

    sync_engine = create_engine(database_url)
    with sync_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{test_schema}"'))
    sync_engine.dispose()

    async_engine = create_async_engine(
        database_url,
        execution_options={"schema_translate_map": {None: test_schema}},
    )
    async with async_engine.begin() as async_conn:
        await async_conn.execute(text(f'SET search_path TO "{test_schema}"'))
        await async_conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with session_factory() as session:
        await session.execute(text(f'SET search_path TO "{test_schema}"'))
        project = Project(
            name="State Machine Target",
            url="https://state.example.com",
            environment="staging",
            status=ProjectStatus.ACTIVE,
        )
        session.add(project)
        await session.flush()
        yield session, project

    await async_engine.dispose()
    cleanup_engine = create_engine(database_url)
    with cleanup_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
    cleanup_engine.dispose()


async def _new_job(db: AsyncSession, project_id: uuid.UUID) -> ScanJob:
    job = ScanJob(
        project_id=project_id,
        execution_mode=ScanExecutionMode.SIMULATION,
        depth=ScanDepth.BLACKBOX,
        profile=ScanProfileName.PASSIVE,
        status=ScanStatus.QUEUED,
        stage="queued",
        progress=0,
    )
    db.add(job)
    await db.flush()
    return job


@pytest.mark.asyncio
async def test_valid_transitions_and_events_and_envelopes(
    scan_state_db: tuple[AsyncSession, Project],
) -> None:
    db, project = scan_state_db
    published: list[tuple[str, dict[str, object]]] = []

    async def capture_pub(channel: str, msg: str) -> None:
        published.append((channel, json.loads(msg)))

    # 1. queued -> running -> completed
    job1 = await _new_job(db, project.id)
    job1 = await transition(
        db, job1, ScanStatus.RUNNING, stage="recon", progress=15, publisher=capture_pub
    )
    assert job1.status == ScanStatus.RUNNING
    assert job1.started_at is not None

    await emit_scan_log(
        db,
        job1.id,
        scanner="httpx",
        level="info",
        message="Probing HTTP endpoints",
        publisher=capture_pub,
    )

    job1_done = await transition(db, job1, ScanStatus.COMPLETED, publisher=capture_pub)
    assert job1_done.status == ScanStatus.COMPLETED
    assert job1_done.finished_at is not None
    assert job1_done.progress == 100

    # 2. queued -> running -> failed
    job2 = await _new_job(db, project.id)
    await transition(db, job2, ScanStatus.RUNNING, publisher=capture_pub)
    job2_done = await transition(
        db, job2, ScanStatus.FAILED, message="Worker crashed", publisher=capture_pub
    )
    assert job2_done.status == ScanStatus.FAILED
    assert job2_done.finished_at is not None

    # 3. queued -> running -> aborted
    job3 = await _new_job(db, project.id)
    await transition(db, job3, ScanStatus.RUNNING, publisher=capture_pub)
    job3_done = await transition(db, job3, ScanStatus.ABORTED, publisher=capture_pub)
    assert job3_done.status == ScanStatus.ABORTED

    # 4. queued -> aborted
    job4 = await _new_job(db, project.id)
    job4_done = await transition(db, job4, ScanStatus.ABORTED, publisher=capture_pub)
    assert job4_done.status == ScanStatus.ABORTED

    # Verify nothing was published BEFORE commit
    assert published == []

    await db.commit()
    await flush_published_events(db)

    # Verify scan_events rows persisted for job1 with event_id
    events = (
        (await db.execute(select(ScanEvent).where(ScanEvent.job_id == job1.id))).scalars().all()
    )
    assert len(events) == 3
    assert all(ev.event_id is not None for ev in events)

    # Verify Redis envelope structure for job1 (including stable event_id)
    job1_msgs = [env for ch, env in published if ch == scan_channel(job1.id)]
    assert [m["type"] for m in job1_msgs] == ["scan.stage", "scan.log", "scan.completed"]
    assert all("ts" in m and "payload" in m and "event_id" in m for m in job1_msgs)
    assert {str(ev.event_id) for ev in events} == {str(m["event_id"]) for m in job1_msgs}


@pytest.mark.asyncio
async def test_invalid_transitions_raise_error(
    scan_state_db: tuple[AsyncSession, Project],
) -> None:
    db, project = scan_state_db

    async def noop_pub(_ch: str, _msg: str) -> None:
        return None

    job = await _new_job(db, project.id)

    for invalid_target in (ScanStatus.COMPLETED, ScanStatus.QUEUED):
        with pytest.raises(InvalidTransitionError):
            await transition(db, job, invalid_target, publisher=noop_pub)

    await transition(db, job, ScanStatus.RUNNING, publisher=noop_pub)
    with pytest.raises(InvalidTransitionError):
        await transition(db, job, ScanStatus.QUEUED, publisher=noop_pub)

    await transition(db, job, ScanStatus.COMPLETED, publisher=noop_pub)
    for terminal_target in (
        ScanStatus.QUEUED,
        ScanStatus.RUNNING,
        ScanStatus.FAILED,
        ScanStatus.ABORTED,
        ScanStatus.COMPLETED,
    ):
        with pytest.raises(InvalidTransitionError):
            await transition(db, job, terminal_target, publisher=noop_pub)


@pytest.mark.asyncio
async def test_redis_pubsub_channel_receives_envelope(
    scan_state_db: tuple[AsyncSession, Project],
) -> None:
    db, project = scan_state_db
    job = await _new_job(db, project.id)
    channel = scan_channel(job.id)

    redis_client = aioredis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(channel)

    async def real_pub(ch: str, msg: str) -> None:
        await redis_client.publish(ch, msg)

    try:
        await transition(
            db, job, ScanStatus.RUNNING, stage="recon", progress=10, publisher=real_pub
        )
        await db.commit()
        await flush_published_events(db)
        received = None
        for _ in range(10):
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg is not None and msg["type"] == "message":
                received = json.loads(str(msg["data"]))
                break
        assert received is not None
        assert received["type"] == "scan.stage"
        assert received["payload"]["jobId"] == str(job.id)
        assert received["payload"]["status"] == "running"
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()
        await redis_client.aclose()


@pytest.mark.asyncio
async def test_racing_claims_and_terminal_writes(
    scan_state_db: tuple[AsyncSession, Project],
) -> None:
    db, project = scan_state_db
    job = await _new_job(db, project.id)
    schema = await db.scalar(text("SELECT current_schema()"))
    assert isinstance(schema, str) and schema.startswith("test_scan_state_")
    await db.commit()
    factory = async_sessionmaker(db.bind, expire_on_commit=False)
    published: list[str] = []

    async def capture(channel: str, message: str) -> None:
        assert channel == scan_channel(job.id)
        published.append(json.loads(message)["event_id"])

    async def race(a: ScanStatus, b: ScanStatus) -> None:
        barrier = asyncio.Barrier(2)

        async def attempt(target: ScanStatus, claimant: str) -> bool:
            async with factory() as session:
                await session.execute(text(f'SET search_path TO "{schema}"'))
                row = await session.get(ScanJob, job.id)
                assert row
                await barrier.wait()
                try:
                    await transition(
                        session,
                        row,
                        target,
                        expected_state=row.status,
                        worker_id=row.worker_id or claimant,
                        publisher=capture,
                    )
                except InvalidTransitionError:
                    await session.rollback()
                    return False
                await session.commit()
                await flush_published_events(session)
                return True

        async with asyncio.timeout(10):
            winners = await asyncio.gather(attempt(a, "one"), attempt(b, "two"))
        assert sorted(winners) == [False, True]
        await db.refresh(job)

    await race(ScanStatus.RUNNING, ScanStatus.RUNNING)
    assert job.worker_id in {"one", "two"}
    owner, started = job.worker_id, job.started_at
    assert started and job.created_at <= started == job.last_heartbeat_at
    assert job.finished_at is None and len(published) == 1
    await race(ScanStatus.COMPLETED, ScanStatus.FAILED)
    assert job.status in {ScanStatus.COMPLETED, ScanStatus.FAILED}
    assert job.started_at == started and job.worker_id == owner
    assert job.finished_at and job.finished_at >= started
    assert job.progress == (100 if job.status == ScanStatus.COMPLETED else 0)
    snapshot = (job.status, job.finished_at, job.updated_at, job.progress, job.worker_id)
    for target in ScanStatus:
        with pytest.raises(InvalidTransitionError):
            await transition(db, job, target, expected_state=ScanStatus.RUNNING, publisher=capture)
    await db.refresh(job)
    assert snapshot == (job.status, job.finished_at, job.updated_at, job.progress, job.worker_id)
    ids = await db.scalars(select(ScanEvent.event_id).where(ScanEvent.job_id == job.id))
    assert len(set(published)) == len(published) == 2
    assert set(published) == {str(key) for key in ids}
    assert job.execution_mode == ScanExecutionMode.SIMULATION


@pytest.mark.asyncio
async def test_savepoints_and_outer_rollback(scan_state_db: tuple[AsyncSession, Project]) -> None:
    db, project = scan_state_db
    job = await _new_job(db, project.id)
    key = job.id
    await db.commit()
    sent: list[str] = []

    async def capture(_channel: str, message: str) -> None:
        sent.append(json.loads(message)["event_id"])

    async with db.begin_nested():
        await transition(db, job, ScanStatus.RUNNING, publisher=capture)
    await flush_published_events(db)
    assert not sent
    await db.rollback()
    await db.commit()
    await flush_published_events(db)
    assert not sent
    await db.refresh(job)
    assert job.status == ScanStatus.QUEUED
    assert await db.scalar(select(ScanEvent.id).where(ScanEvent.job_id == key)) is None
    await transition(db, job, ScanStatus.RUNNING, publisher=capture)
    nested = await db.begin_nested()
    await emit_scan_log(
        db, key, scanner="fixture", level="info", message="discard", publisher=capture
    )
    await nested.rollback()
    async with db.begin_nested():
        kept = await emit_scan_log(
            db, key, scanner="fixture", level="info", message="keep", publisher=capture
        )
    await flush_published_events(db)
    assert not sent
    await db.commit()
    await flush_published_events(db)
    ids = await db.scalars(select(ScanEvent.event_id).where(ScanEvent.job_id == key))
    assert len(sent) == 2 and sent[-1] == str(kept.event_id)
    assert set(sent) == {str(key) for key in ids}


@pytest.mark.asyncio
async def test_progress_and_claim_owner(scan_state_db: tuple[AsyncSession, Project]) -> None:
    db, project = scan_state_db
    job = await _new_job(db, project.id)
    for value in (-1, 101, 100, True):
        with pytest.raises(InvalidTransitionError):
            await transition(db, job, ScanStatus.RUNNING, progress=value)
    await transition(db, job, ScanStatus.RUNNING, progress=30, worker_id="owner")
    for worker in ("other", None):
        with pytest.raises(InvalidTransitionError):
            await transition(db, job, ScanStatus.COMPLETED, worker_id=worker)
    with pytest.raises(InvalidTransitionError):
        await transition(db, job, ScanStatus.FAILED, worker_id="owner", progress=29)
    with pytest.raises(InvalidTransitionError):
        await transition(db, job, ScanStatus.COMPLETED, worker_id="owner", progress=90)
    await transition(db, job, ScanStatus.ABORTED)
    assert job.worker_id == "owner" and job.progress == 30


@pytest.mark.asyncio
async def test_immutable_mode(scan_state_db: tuple[AsyncSession, Project]) -> None:
    db, project = scan_state_db
    job = await _new_job(db, project.id)
    await db.commit()
    with pytest.raises(ValueError, match="execution_mode"):
        job.execution_mode = ScanExecutionMode.ORCHESTRATION_TEST
        await db.flush()
    await db.rollback()
    await db.refresh(job)
    assert job.execution_mode == ScanExecutionMode.SIMULATION


@pytest.mark.asyncio
async def test_late_updates_and_stale_reconciliation(
    scan_state_db: tuple[AsyncSession, Project],
) -> None:
    db, project = scan_state_db
    job = await _new_job(db, project.id)
    key = job.id
    publish = AsyncMock()
    await transition(db, job, ScanStatus.RUNNING, worker_id="owner", publisher=publish)
    await db.commit()
    await flush_published_events(db)
    first = job.last_heartbeat_at
    assert first is not None
    cutoff = datetime.now(UTC)
    assert not await ScanRepository.record_heartbeat(db, key, "other", container_id="bad")
    assert await ScanRepository.record_heartbeat(db, key, "owner", container_id="fixture")
    assert not await ScanRepository.record_heartbeat(db, key, "owner", container_id="other")
    with pytest.raises(InvalidTransitionError):
        await transition(db, job, ScanStatus.FAILED, stale_before=cutoff, publisher=publish)
    await db.refresh(job)
    assert job.last_heartbeat_at and job.last_heartbeat_at >= cutoff >= first
    heartbeat = job.last_heartbeat_at
    await transition(db, job, ScanStatus.COMPLETED, worker_id="owner", publisher=publish)
    await db.commit()
    await flush_published_events(db)
    finished = job.finished_at
    assert finished and finished >= heartbeat
    assert not await ScanRepository.record_heartbeat(db, key, "owner", container_id="late")
    assert not await ScanRepository.record_heartbeat(db, key, "owner")
    with pytest.raises(InvalidTransitionError):
        await emit_scan_log(
            db,
            key,
            worker_id="owner",
            scanner="fixture",
            level="info",
            message="late",
            publisher=publish,
        )
    await db.commit()
    await flush_published_events(db)
    assert publish.await_count == 2
    with pytest.raises(ValueError, match="guarded"):
        job.container_id = "late"
        await db.flush()
    await db.rollback()
    await db.refresh(job)
    assert job.container_id == "fixture"
    assert job.last_heartbeat_at == heartbeat
    assert job.updated_at == job.finished_at == finished
    assert job.progress == 100 and job.status == ScanStatus.COMPLETED
