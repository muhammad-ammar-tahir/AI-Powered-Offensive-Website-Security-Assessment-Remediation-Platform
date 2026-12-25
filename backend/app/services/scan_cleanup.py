import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.scan_job import ScanCleanupTask, ScanJob
from app.services.worker_supervisor import LocalPipelineSupervisor, ScanWorker

INITIAL_RETRY_SECONDS = 30
MAX_RETRY_SECONDS = 900
CLEANUP_TIMEOUT_SECONDS = 20


def cleanup_retry_delay(attempts: int) -> int:
    """Calculate bounded exponential retry delay."""

    if attempts < 1:
        raise ValueError("Attempts must be positive")

    return min(
        INITIAL_RETRY_SECONDS * (1 << min(attempts - 1, 5)),
        MAX_RETRY_SECONDS,
    )


async def process_pending_cleanup(
    db: AsyncSession,
    *,
    scan_worker: ScanWorker | LocalPipelineSupervisor,
    job_id: uuid.UUID | None = None,
) -> str:
    """Process one due cleanup record.

    The caller owns the database transaction and must
    commit on success or roll back on failure.
    """

    now = datetime.now(UTC)

    stmt = (
        select(ScanCleanupTask)
        .where(
            ScanCleanupTask.status == "pending",
            or_(
                ScanCleanupTask.next_attempt_at.is_(None),
                ScanCleanupTask.next_attempt_at <= now,
            ),
        )
        .order_by(
            ScanCleanupTask.next_attempt_at.asc().nulls_first(),
            ScanCleanupTask.job_id,
        )
        .limit(1)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )

    if job_id is not None:
        stmt = stmt.where(ScanCleanupTask.job_id == job_id)

    record = (
        await db.execute(stmt)
    ).scalar_one_or_none()

    if record is None:
        return "no_pending_cleanup"

    record.attempts += 1

    error = None

    identity = str(record.job_id)
    local = isinstance(scan_worker, LocalPipelineSupervisor)
    if local and record.container_id != f"fixture-{identity}":
        error = "resource_identity_unverified"
    elif not local and (record.container_id or "").startswith("fixture-"):
        error = "fixture_ownership_unverified"
    elif not record.container_id:
        # Never turn an interrupted offline fixture into a host discovery call.
        job = await db.get(ScanJob, record.job_id)
        if job is None or job.is_local_fixture:
            error = "resource_identity_unverified"

    if error is None:
        try:
            async with asyncio.timeout(CLEANUP_TIMEOUT_SECONDS):
                result = await scan_worker.cleanup_job(
                    identity, container_id=record.container_id,
                )
            if local:
                if result != {"container": "removed", "rules": "none"}:
                    error = "cleanup_response_unverified"
            elif (
                not isinstance(result, dict)
                or result.get("container") not in ("removed", "not_found")
                or result.get("rules") != "removed"
                or result.get("verified_job_id", identity) != identity
                or (
                    (not record.container_id or result.get("container") == "not_found")
                    and result.get("verified_job_id") != identity
                )
            ):
                error = "cleanup_response_unverified"
        except TimeoutError:
            error = "cleanup_timeout"
        except Exception:
            error = "supervisor_cleanup_failed"

    finished_at = datetime.now(UTC)
    record.updated_at = finished_at

    if error is None:
        record.status = "completed"
        record.completed_at = finished_at
        record.next_attempt_at = None
        record.last_error = None

        outcome = "completed"

    else:
        record.status = "pending"
        record.completed_at = None
        record.last_error = error
        record.next_attempt_at = (
            finished_at
            + timedelta(
                seconds=cleanup_retry_delay(
                    record.attempts
                )
            )
        )

        outcome = "retry_scheduled"

    await db.flush()

    return outcome

async def cleanup_after_commit(db: AsyncSession, job_id: uuid.UUID, worker: ScanWorker) -> None:
    """Try only this job after its terminal transaction has committed."""
    await process_pending_cleanup(db, scan_worker=worker, job_id=job_id)
    await db.commit()
