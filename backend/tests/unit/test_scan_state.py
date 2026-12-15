import json
import os
import uuid
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
import redis.asyncio as aioredis
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base, Project, ScanEvent, ScanJob
from app.models.enums import ProjectStatus, ScanDepth, ScanProfileName, ScanStatus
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
        await db.execute(select(ScanEvent).where(ScanEvent.job_id == job1.id))
    ).scalars().all()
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
