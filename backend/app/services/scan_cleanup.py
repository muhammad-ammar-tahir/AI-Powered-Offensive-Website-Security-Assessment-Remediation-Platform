import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.scan_job import ScanCleanupTask
from app.services.worker_supervisor import ScanWorker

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
    scan_worker: ScanWorker,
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
    )

    record = (
        await db.execute(stmt)
    ).scalar_one_or_none()

    if record is None:
        return "no_pending_cleanup"

    record.attempts += 1

    error = None

    if not record.container_id:
        # Do not report completion until job-level
        # resource discovery has been implemented.
        error = "resource_identity_unverified"

    else:
        try:
            async with asyncio.timeout(
                CLEANUP_TIMEOUT_SECONDS
            ):
                result = await scan_worker.cleanup_job(
                    str(record.job_id),
                    container_id=record.container_id,
                )

            if (
                not isinstance(result, dict)
                or result.get("container")
                not in {"removed", "not_found"}
                or result.get("rules") != "removed"
            ):
                error = "cleanup_response_unverified"

        except TimeoutError:
            error = "cleanup_timeout"

        except Exception:
            # Avoid storing potentially sensitive
            # infrastructure exception details.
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
