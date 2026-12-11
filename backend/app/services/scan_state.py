import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import ScanEvent, ScanJob
from app.models.enums import ScanStatus

ALLOWED_TRANSITIONS: dict[ScanStatus, frozenset[ScanStatus]] = {
    ScanStatus.QUEUED: frozenset({ScanStatus.RUNNING, ScanStatus.ABORTED}),
    ScanStatus.RUNNING: frozenset({ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.ABORTED}),
    ScanStatus.COMPLETED: frozenset(),
    ScanStatus.FAILED: frozenset(),
    ScanStatus.ABORTED: frozenset(),
}

TERMINAL_STATES: frozenset[ScanStatus] = frozenset(
    {ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.ABORTED}
)

RedisPublisher = Callable[[str, str], Awaitable[None]]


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
    """Publish a JSON event string to a Redis channel."""
    settings = get_settings()
    client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        await client.publish(channel, message)
    except Exception:
        # Non-fatal when Redis is unavailable during isolated unit tests
        return
    finally:
        await client.aclose()


def build_event_envelope(
    event_type: str,
    payload: dict[str, object],
    ts: datetime | None = None,
) -> dict[str, object]:
    """Build a WebSocketScanEvent JSON envelope matching frontend types/domain.ts."""
    timestamp = (ts or datetime.now(UTC)).isoformat()
    return {
        "type": event_type,
        "payload": payload,
        "ts": timestamp,
    }


async def _publish(
    channel: str,
    envelope: dict[str, object],
    publisher: RedisPublisher | None,
) -> None:
    pub = publisher or default_redis_publisher
    await pub(channel, json.dumps(envelope))


async def transition(
    db: AsyncSession,
    job: ScanJob,
    to_state: ScanStatus,
    *,
    stage: str | None = None,
    progress: int | None = None,
    scanner: str = "controller",
    message: str | None = None,
    publisher: RedisPublisher | None = None,
) -> ScanJob:
    """Validate and apply a scan job state transition, emit scan_events, and publish to Redis."""
    from_state = job.status
    allowed = ALLOWED_TRANSITIONS.get(from_state, frozenset())
    if to_state not in allowed:
        raise InvalidTransitionError(from_state, to_state)

    now = datetime.now(UTC)
    job.status = to_state

    if to_state == ScanStatus.RUNNING:
        if job.started_at is None:
            job.started_at = now
        if stage is not None:
            job.stage = stage
        elif job.stage == "queued":
            job.stage = "running"
    elif to_state in TERMINAL_STATES:
        job.finished_at = now
        if stage is not None:
            job.stage = stage
        if to_state == ScanStatus.COMPLETED and progress is None:
            job.progress = 100

    if progress is not None:
        job.progress = progress

    level = (
        "error"
        if to_state == ScanStatus.FAILED
        else ("warn" if to_state == ScanStatus.ABORTED else "info")
    )
    event_msg = message or f"Scan transitioned {from_state.value} -> {to_state.value}"
    db.add(
        ScanEvent(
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
        )
    await _publish(channel, envelope, publisher)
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
    """Persist a ScanEvent log line and publish a scan.log envelope to Redis."""
    now = datetime.now(UTC)
    event = ScanEvent(
        job_id=job_id,
        timestamp=now,
        scanner=scanner,
        level=level,
        message=message,
    )
    db.add(event)
    await db.flush()

    envelope = build_event_envelope(
        "scan.log",
        {
            "jobId": str(job_id),
            "timestamp": now.isoformat(),
            "scanner": scanner,
            "level": level,
            "message": message,
        },
        ts=now,
    )
    await _publish(scan_channel(job_id), envelope, publisher)
    return event


async def publish_scan_finding(
    job_id: uuid.UUID,
    finding_payload: dict[str, object],
    *,
    publisher: RedisPublisher | None = None,
) -> None:
    """Publish a scan.finding envelope to Redis channel scan:{job_id}."""
    envelope = build_event_envelope("scan.finding", finding_payload)
    await _publish(scan_channel(job_id), envelope, publisher)
