import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import AsyncSessionLocal
from app.models import ScanJob
from app.models.enums import AuditResult, ScanStatus
from app.services.audit import AuditService
from app.services.scan_state import InvalidTransitionError, flush_published_events, transition
from app.services.worker_supervisor import ScanWorker

logger = logging.getLogger(__name__)

DEFAULT_STALE_HEARTBEAT_SECONDS = 120


async def reconcile_stale_scans(
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    stale_threshold_seconds: int = DEFAULT_STALE_HEARTBEAT_SECONDS,
    scan_worker: ScanWorker | None = None,
) -> list[str]:
    """Find running scans with stale heartbeats, mark them failed, and clean up containers/rules."""
    factory = session_factory or AsyncSessionLocal
    worker = scan_worker or ScanWorker()
    cutoff = datetime.now(UTC) - timedelta(seconds=stale_threshold_seconds)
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
        stale_jobs = list((await db.execute(stmt)).scalars().all())

        for job in stale_jobs:
            container_id = job.container_id
            try:
                await transition(
                    db,
                    job,
                    ScanStatus.FAILED,
                    expected_state=ScanStatus.RUNNING,
                    stage="stale_timeout",
                    scanner="reconciler",
                    message=(
                        f"Scan marked failed by startup reconciliation "
                        f"(heartbeat stale > {stale_threshold_seconds}s)"
                    ),
                )
            except InvalidTransitionError:
                continue

            await AuditService.record(
                db,
                actor_id=job.created_by,
                actor_email="system@local",
                action="scan.reconciled_failed",
                target=str(job.id),
                ip="127.0.0.1",
                result=AuditResult.FAILURE,
                details={"stale_threshold_seconds": stale_threshold_seconds},
            )
            await db.commit()
            await flush_published_events(db)
            reconciled_ids.append(str(job.id))

            try:
                await worker.cleanup_job(str(job.id), container_id=container_id)
            except Exception:
                logger.warning(
                    "Supervisor cleanup failed during reconciliation for job %s",
                    job.id,
                    exc_info=True,
                )

    return reconciled_ids

