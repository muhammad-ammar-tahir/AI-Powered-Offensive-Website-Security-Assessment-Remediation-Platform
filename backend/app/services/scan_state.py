import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import redis.asyncio as aioredis
from sqlalchemy import event, func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ScanEvent, ScanJob
from app.models.scan_job import ScanCleanupTask
from app.models.enums import ScanStatus

logger = logging.getLogger(__name__)

ALLOWED_TRANSITIONS: dict[ScanStatus, frozenset[ScanStatus]] = {
    ScanStatus.QUEUED: frozenset({ScanStatus.RUNNING, ScanStatus.FAILED, ScanStatus.ABORTED}),
    ScanStatus.RUNNING: frozenset({ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.ABORTED}),
    ScanStatus.COMPLETED: frozenset(),
    ScanStatus.FAILED: frozenset(),
    ScanStatus.ABORTED: frozenset(),
}

TERMINAL_STATES: frozenset[ScanStatus] = frozenset(
    {ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.ABORTED}
)

RedisPublisher = Callable[[str, str], Awaitable[None]]
PendingEvent = tuple[str, dict[str, object], RedisPublisher | None]


class InvalidTransitionError(Exception):
    """Raised when a scan job state transition violates the state machine."""

    def __init__(self, from_state: ScanStatus, to_state: ScanStatus) -> None:
        self.from_state = from_state
        self.to_state = to_state
        super().__init__(
            f"Invalid scan job transition: {from_state.value} -> {to_state.value}"
        )


def scan_channel(job_id: uuid.UUID | str) -> str:
    """Return Redis pub/sub channel name for a scan job."""
    return f"scan:{job_id}"


async def default_redis_publisher(channel: str, message: str) -> None:
    """Publish a JSON event string to a Redis channel; log failures (polling is fallback)."""
    settings = get_settings()
    client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        await client.publish(channel, message)
    except Exception as exc:
        logger.warning("Redis publish failed for channel %s: %s", channel, exc, exc_info=True)
        return
    finally:
        await client.aclose()


def build_event_envelope(
    event_type: str,
    payload: dict[str, object],
    ts: datetime | None = None,
    event_id: uuid.UUID | str | None = None,
    job_id: uuid.UUID | str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """Build a validated WebSocketScanEvent JSON envelope."""
    timestamp = (ts or datetime.now(UTC)).isoformat()
    resolved_id = str(event_id or uuid.uuid4())
    resolved_job_id = str(job_id or payload.get("jobId") or payload.get("job_id") or "")
    resolved_status = status or str(payload.get("status") or "running")
    return {
        "event_id": resolved_id,
        "job_id": resolved_job_id,
        "type": event_type,
        "status": resolved_status,
        "payload": payload,
        "created_at": timestamp,
        "ts": timestamp,
    }


async def _publish(
    channel: str,
    envelope: dict[str, object],
    publisher: RedisPublisher | None,
) -> None:
    pub = publisher or default_redis_publisher
    await pub(channel, json.dumps(envelope))


async def _publish_batch(batch: list[PendingEvent]) -> None:
    for channel, envelope, publisher in batch:
        try:
            await _publish(channel, envelope, publisher)
        except Exception as exc:
            logger.warning(
                "Post-commit event publish failed for %s: %s", channel, exc, exc_info=True
            )


def _ensure_session_hooks(sync_session: Session) -> None:
    if sync_session.info.get("_scan_events_hooked"):
        return
    sync_session.info["_scan_events_hooked"] = True

    @event.listens_for(sync_session, "after_commit")
    def _on_after_commit(session: Session) -> None:
        batch: list[PendingEvent] = session.info.pop("_pending_scan_events", [])
        if not batch:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(_publish_batch(batch))
        tasks: list[asyncio.Task[None]] = session.info.setdefault("_publish_tasks", [])
        tasks.append(task)

    @event.listens_for(sync_session, "after_rollback")
    def _on_after_rollback(session: Session) -> None:
        session.info.pop("_pending_scan_events", None)


def _queue_post_commit_publish(
    db: AsyncSession,
    channel: str,
    envelope: dict[str, object],
    publisher: RedisPublisher | None,
) -> None:
    _ensure_session_hooks(db.sync_session)
    pending: list[PendingEvent] = db.sync_session.info.setdefault("_pending_scan_events", [])
    pending.append((channel, envelope, publisher))


async def flush_published_events(db: AsyncSession) -> None:
    """Await any post-commit publish tasks scheduled for this session."""
    tasks: list[asyncio.Task[None]] = db.sync_session.info.pop("_publish_tasks", [])
    if tasks:
        await asyncio.gather(*tasks)


async def _register_cleanup_obligation(
    db: AsyncSession,
    job: ScanJob,
    to_state: ScanStatus,
    now: datetime,
) -> None:
    """Persist cleanup obligations in the scan transaction."""

    if to_state == ScanStatus.RUNNING:
        await db.execute(
            insert(ScanCleanupTask).values(
                job_id=job.id,
                status="awaiting_terminal",
                attempts=0,
            )
        )

    elif to_state in TERMINAL_STATES:
        stmt = insert(ScanCleanupTask).values(
            job_id=job.id,
            container_id=job.container_id,
            status="pending",
            attempts=0,
            next_attempt_at=now,
            updated_at=now,
        )

        stmt = stmt.on_conflict_do_update(
            index_elements=[ScanCleanupTask.job_id],
            set_={
                "status": "pending",
                "container_id": func.coalesce(
                    stmt.excluded.container_id,
                    ScanCleanupTask.container_id,
                ),
                "next_attempt_at": now,
                "updated_at": now,
            },
            where=(
                ScanCleanupTask.status
                == "awaiting_terminal"
            ),
        )

        await db.execute(stmt)


async def transition(
    db: AsyncSession,
    job: ScanJob,
    to_state: ScanStatus,
    *,
    expected_state: ScanStatus | None = None,
    stage: str | None = None,
    progress: int | None = None,
    scanner: str = "controller",
    message: str | None = None,
    worker_id: str | None = None,
    last_dispatch_error: str | None = None,
    publisher: RedisPublisher | None = None,
) -> ScanJob:
    """Atomically transition a ScanJob via conditional UPDATE and queue post-commit publish."""
    from_state = expected_state if expected_state is not None else job.status
    allowed = ALLOWED_TRANSITIONS.get(from_state, frozenset())
    if to_state not in allowed:
        raise InvalidTransitionError(from_state, to_state)

    await db.flush()
    now = datetime.now(UTC)

    update_values: dict[str, object] = {
        "status": to_state,
        "updated_at": now,
    }

    if to_state == ScanStatus.RUNNING:
        if job.started_at is None:
            update_values["started_at"] = now
        update_values["last_heartbeat_at"] = now
        if stage is not None:
            update_values["stage"] = stage
        elif job.stage == "queued":
            update_values["stage"] = "running"
    elif to_state in TERMINAL_STATES:
        update_values["finished_at"] = now
        if stage is not None:
            update_values["stage"] = stage
        if to_state == ScanStatus.COMPLETED and progress is None:
            update_values["progress"] = 100

    if progress is not None:
        update_values["progress"] = progress
    if worker_id is not None:
        update_values["worker_id"] = worker_id
    if last_dispatch_error is not None:
        update_values["last_dispatch_error"] = last_dispatch_error

    stmt = (
        update(ScanJob)
        .where(ScanJob.id == job.id, ScanJob.status == from_state)
        .values(**update_values)
        .returning(ScanJob.id)
    )
    updated_id = (await db.execute(stmt)).scalar_one_or_none()
    if updated_id is None:
        raise InvalidTransitionError(from_state, to_state)

    await db.refresh(job)

    await _register_cleanup_obligation(
        db, job, to_state, now
    )

    level = (
        "error"
        if to_state == ScanStatus.FAILED
        else ("warn" if to_state == ScanStatus.ABORTED else "info")
    )
    event_msg = message or f"Scan transitioned {from_state.value} -> {to_state.value}"
    event_uuid = uuid.uuid4()
    db.add(
        ScanEvent(
            event_id=event_uuid,
            job_id=job.id,
            timestamp=now,
            scanner=scanner,
            level=level,
            message=event_msg,
        )
    )
    await db.flush()

    channel = scan_channel(job.id)
    if to_state in TERMINAL_STATES:
        envelope = build_event_envelope(
            "scan.completed",
            {
                "jobId": str(job.id),
                "status": to_state.value,
                "finishedAt": now.isoformat(),
            },
            ts=now,
            event_id=event_uuid,
            job_id=job.id,
            status=to_state.value,
        )
    else:
        envelope = build_event_envelope(
            "scan.stage",
            {
                "jobId": str(job.id),
                "stage": job.stage,
                "progress": job.progress,
                "status": job.status.value,
            },
            ts=now,
            event_id=event_uuid,
            job_id=job.id,
            status=job.status.value,
        )
    _queue_post_commit_publish(db, channel, envelope, publisher)
    return job


async def emit_scan_log(
    db: AsyncSession,
    job_id: uuid.UUID,
    *,
    scanner: str,
    level: str,
    message: str,
    publisher: RedisPublisher | None = None,
) -> ScanEvent:
    """Persist a ScanEvent log line and queue a post-commit scan.log envelope to Redis."""
    now = datetime.now(UTC)
    event_uuid = uuid.uuid4()
    scan_event = ScanEvent(
        event_id=event_uuid,
        job_id=job_id,
        timestamp=now,
        scanner=scanner,
        level=level,
        message=message,
    )
    db.add(scan_event)
    await db.flush()

    envelope = build_event_envelope(
        "scan.log",
        {
            "event_id": str(event_uuid),
            "jobId": str(job_id),
            "timestamp": now.isoformat(),
            "created_at": now.isoformat(),
            "scanner": scanner,
            "level": level,
            "message": message,
        },
        ts=now,
        event_id=event_uuid,
        job_id=job_id,
        status="running",
    )
    _queue_post_commit_publish(db, scan_channel(job_id), envelope, publisher)
    return scan_event


async def publish_scan_finding(
    job_id: uuid.UUID,
    finding_payload: dict[str, object],
    *,
    db: AsyncSession | None = None,
    publisher: RedisPublisher | None = None,
) -> None:
    """Publish a scan.finding event (post-commit when db session is provided)."""
    envelope = build_event_envelope(
        "scan.finding",
        finding_payload,
        job_id=job_id,
        status="running",
    )
    if db is not None:
        _queue_post_commit_publish(db, scan_channel(job_id), envelope, publisher)
    else:
        await _publish(scan_channel(job_id), envelope, publisher)
