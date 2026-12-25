import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import AsyncSessionLocal
from app.models import ScanJob
from app.models.enums import AuditResult, ScanStatus
from app.models.scan_job import ScanCleanupTask
from app.services.audit import AuditService
from app.services.job_lifecycle_lock import JobLifecycleBusyError, acquire_job_lifecycle_lock
from app.services.scan_cleanup import cleanup_after_commit
from app.services.scan_state import (
    DISPATCH_REVIEW,
    TERMINAL_STATES,
    InvalidTransitionError,
    flush_published_events,
    transition,
)
from app.services.worker_supervisor import ScanWorker, offline_evidence

logger = logging.getLogger(__name__)

DEFAULT_STALE_HEARTBEAT_SECONDS = 120
DISPATCH_REVIEW_AFTER = timedelta(minutes=15)
RECOVERY_BATCH_SIZE = 3


async def _review_dispatch(db: AsyncSession, now: datetime, limit: int) -> None:
    """Hold old unclaimed deliveries for head review. Never publish another job."""
    uncertain = and_(
        ScanJob.status == ScanStatus.QUEUED,
        ScanJob.stage != DISPATCH_REVIEW,
        ScanJob.worker_id.is_(None),
        ScanJob.started_at.is_(None),
        ScanJob.finished_at.is_(None),
        ScanJob.last_heartbeat_at.is_(None),
        ScanJob.updated_at < now - DISPATCH_REVIEW_AFTER,
    )
    candidates = list(await db.scalars(
        select(ScanJob.id).where(uncertain).order_by(ScanJob.updated_at, ScanJob.id).limit(limit)
    ))
    for key in candidates:
        try:
            await acquire_job_lifecycle_lock(db, str(key))
        except JobLifecycleBusyError:
            continue
        changed = await db.scalar(
            update(ScanJob).where(ScanJob.id == key, uncertain)
            .values(stage=DISPATCH_REVIEW, updated_at=now,
                    last_dispatch_error="Dispatch unconfirmed. Manual review required.")
            .returning(ScanJob.id)
        )
        if changed:
            await AuditService.record(
                db, actor_id=None, actor_email="system@local", action="scan.dispatch_review",
                target=str(key), ip="127.0.0.1", result=AuditResult.FAILURE,
            )
        await db.commit()


async def _recover_abandoned_cleanup(db: AsyncSession, now: datetime, limit: int) -> None:
    """Requeue stranded obligations without assuming any resource is absent."""
    rows = await db.execute(
        select(ScanCleanupTask, ScanJob.container_id)
        .outerjoin(ScanJob, ScanJob.id == ScanCleanupTask.job_id)
        .where(
            ScanCleanupTask.status == "awaiting_terminal",
            or_(ScanJob.status.in_(TERMINAL_STATES), ScanJob.id.is_(None)),
        )
        .order_by(ScanCleanupTask.updated_at, ScanCleanupTask.job_id)
        .limit(limit)
        .with_for_update(of=ScanCleanupTask, skip_locked=True)
        .execution_options(populate_existing=True)
    )
    for obligation, container_id in rows:
        obligation.status = "pending"
        obligation.container_id = obligation.container_id or container_id
        obligation.completed_at = None
        obligation.updated_at = now
        obligation.next_attempt_at = now
    await db.commit()


async def reconcile_stale_scans(
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    stale_threshold_seconds: int = DEFAULT_STALE_HEARTBEAT_SECONDS,
    scan_worker: ScanWorker | None = None,
    defer_cleanup: bool = False,
    limit: int = RECOVERY_BATCH_SIZE,
) -> list[str]:
    """Run one bounded pass per category on startup and on each cleanup tick."""
    if limit < 1 or stale_threshold_seconds < 1:
        raise ValueError("Recovery bounds must be positive")
    factory = session_factory or AsyncSessionLocal
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=stale_threshold_seconds)
    reconciled_ids: list[str] = []

    async with factory() as db:
        stmt = select(ScanJob).where(
            ScanJob.status == ScanStatus.RUNNING,
            or_(
                ScanJob.last_heartbeat_at < cutoff,
                and_(
                    ScanJob.last_heartbeat_at.is_(None),
                    ScanJob.started_at < cutoff,
                ),
            ),
        )
        stmt = stmt.order_by(
            func.coalesce(ScanJob.last_heartbeat_at, ScanJob.started_at), ScanJob.id,
        ).limit(limit)
        stale_jobs = list((await db.execute(stmt)).scalars().all())

        for job in stale_jobs:
            try:
                await transition(
                    db,
                    job,
                    ScanStatus.FAILED,
                    expected_state=ScanStatus.RUNNING,
                    stale_before=cutoff,
                    stage="stale_timeout",
                    scanner="reconciler",
                    message=(
                        "Execution interrupted. Manual review required "
                        f"(heartbeat stale > {stale_threshold_seconds}s)"
                    ),
                )
            except (InvalidTransitionError, JobLifecycleBusyError):
                # Release this job key before inspecting another stale candidate.
                await db.commit()
                continue

            await AuditService.record(
                db,
                actor_id=job.created_by,
                actor_email="system@local",
                action="scan.reconciled_failed",
                target=str(job.id),
                ip="127.0.0.1",
                result=AuditResult.FAILURE,
                details={
                    "stale_threshold_seconds": stale_threshold_seconds,
                    "execution_mode": job.execution_mode.value,
                    **(offline_evidence(job.execution_mode) if job.is_local_fixture else {}),
                },
            )
            await db.commit()
            await flush_published_events(db)
            reconciled_ids.append(str(job.id))

            if defer_cleanup or job.is_local_fixture:
                continue
            worker = scan_worker or ScanWorker()
            try:
                await cleanup_after_commit(db, job.id, worker)
            except Exception:
                logger.warning(
                    "Supervisor cleanup failed during reconciliation for job %s",
                    job.id,
                )

        await _review_dispatch(db, now, limit)
        await _recover_abandoned_cleanup(db, now, limit)
    return reconciled_ids

