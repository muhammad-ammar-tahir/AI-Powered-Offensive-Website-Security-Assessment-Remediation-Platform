import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.models import ScanJob
from app.models.enums import AuditResult, ScanStatus
from app.services.audit import AuditService
from app.services.scan_state import emit_scan_log, transition
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.health_check")  # type: ignore[untyped-decorator]
def health_check() -> dict[str, str]:
    """Verify worker liveness and return readiness payload."""
    return {"status": "worker_ready"}


async def _execute_placeholder_scan(job_id: str) -> dict[str, str]:
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    parsed_id = uuid.UUID(job_id)

    try:
        async with session_factory() as db:
            job = (
                await db.execute(select(ScanJob).where(ScanJob.id == parsed_id))
            ).scalar_one_or_none()
            if job is None or job.status != ScanStatus.QUEUED:
                return {"job_id": job_id, "status": job.status.value if job else "missing"}

            await transition(
                db,
                job,
                ScanStatus.RUNNING,
                stage="recon",
                progress=15,
                scanner="placeholder",
                message="[placeholder] Worker started placeholder scan execution",
            )
            await emit_scan_log(
                db,
                job.id,
                scanner="placeholder",
                level="info",
                message="[placeholder] Initializing isolated worker sandbox (placeholder)",
            )
            await db.commit()

        await asyncio.sleep(3)

        async with session_factory() as db:
            job = (
                await db.execute(select(ScanJob).where(ScanJob.id == parsed_id))
            ).scalar_one_or_none()
            if job is None or job.status != ScanStatus.RUNNING:
                return {"job_id": job_id, "status": job.status.value if job else "missing"}

            await emit_scan_log(
                db,
                job.id,
                scanner="placeholder",
                level="info",
                message="[placeholder] Completed simulated recon & normalization (placeholder)",
            )
            await transition(
                db,
                job,
                ScanStatus.COMPLETED,
                stage="completed",
                progress=100,
                scanner="placeholder",
                message="[placeholder] Placeholder scan completed",
            )
            await AuditService.record(
                db,
                actor_id=job.created_by,
                actor_email="worker@local",
                action="scan.completed",
                target=str(job.id),
                ip="127.0.0.1",
                result=AuditResult.SUCCESS,
                details={"project_id": str(job.project_id)},
            )
            await db.commit()
            return {"job_id": job_id, "status": job.status.value}
    finally:
        await engine.dispose()


@celery_app.task(name="app.workers.tasks.run_scan")  # type: ignore[untyped-decorator]
def run_scan(job_id: str) -> dict[str, str]:
    """Placeholder Celery task for scan execution (real scanners arrive in Phase S*)."""
    return asyncio.run(_execute_placeholder_scan(job_id))
