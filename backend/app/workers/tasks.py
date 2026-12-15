import asyncio
import contextlib
import logging
import socket
import uuid
from datetime import UTC, datetime

from celery.signals import worker_ready
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.models import ScanJob
from app.models.enums import AuditResult, ScanExecutionMode, ScanStatus
from app.services.audit import AuditService
from app.services.scan_state import (
    InvalidTransitionError,
    emit_scan_log,
    flush_published_events,
    transition,
)
from app.services.worker_supervisor import ContainerSpawnRequest, ScanWorker
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

HEARTBEAT_INTERVAL_SECONDS = 5.0


@celery_app.task(name="app.workers.tasks.health_check")  # type: ignore[untyped-decorator]
def health_check() -> dict[str, str]:
    """Verify worker liveness and return readiness payload."""
    return {"status": "worker_ready"}


async def _heartbeat_loop(
    session_factory: async_sessionmaker[AsyncSession],
    job_id: uuid.UUID,
    interval_seconds: float,
    stop_event: asyncio.Event,
) -> None:
    """Periodically update ScanJob.last_heartbeat_at while the scan is running."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            break
        except TimeoutError:
            pass

        try:
            async with session_factory() as db:
                await db.execute(
                    update(ScanJob)
                    .where(ScanJob.id == job_id, ScanJob.status == ScanStatus.RUNNING)
                    .values(last_heartbeat_at=datetime.now(UTC))
                )
                await db.commit()
        except Exception:
            logger.warning("Heartbeat update failed for job %s", job_id, exc_info=True)


async def _execute_scan(
    job_id: str,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    scan_worker: ScanWorker | None = None,
    heartbeat_interval: float = HEARTBEAT_INTERVAL_SECONDS,
) -> dict[str, str]:
    owns_engine = session_factory is None
    engine = None
    if session_factory is None:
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
    worker = scan_worker or ScanWorker()
    worker_id = socket.gethostname()
    container_id: str | None = None
    owns_execution = False
    execution_mode = ScanExecutionMode.SIMULATION
    heartbeat_stop = asyncio.Event()
    heartbeat_task: asyncio.Task[None] | None = None

    try:
        async with session_factory() as db:
            job = (
                await db.execute(select(ScanJob).where(ScanJob.id == parsed_id))
            ).scalar_one_or_none()
            if job is None or job.status != ScanStatus.QUEUED:
                return {"job_id": job_id, "status": job.status.value if job else "missing"}

            execution_mode = job.execution_mode

            try:
                await transition(
                    db,
                    job,
                    ScanStatus.RUNNING,
                    expected_state=ScanStatus.QUEUED,
                    stage="orchestration"
                    if execution_mode == ScanExecutionMode.ORCHESTRATION_TEST
                    else "recon",
                    progress=15,
                    scanner="worker",
                    worker_id=worker_id,
                    message=(
                        f"Worker {worker_id} started {execution_mode.value} execution"
                    ),
                )
            except InvalidTransitionError:
                await db.rollback()
                return {"job_id": job_id, "status": "conflict"}

            if execution_mode in {
                ScanExecutionMode.ORCHESTRATION_TEST,
                ScanExecutionMode.SIMULATION,
            }:
                await emit_scan_log(
                    db,
                    job.id,
                    scanner="worker",
                    level="info",
                    message="Preparing orchestration container request",
                )
            await db.commit()
            owns_execution = True
            await flush_published_events(db)

        if execution_mode == ScanExecutionMode.REAL:
            raise NotImplementedError(
                "Real scanner backend is not registered yet (Phase S1+); refusing to run"
            )

        heartbeat_task = asyncio.create_task(
            _heartbeat_loop(session_factory, parsed_id, heartbeat_interval, heartbeat_stop)
        )

        # Documented orchestration path: container start -> log write -> container stop
        spawn_result = await worker.spawn(ContainerSpawnRequest(job_id=job_id))
        container_id = spawn_result.get("container_id")

        if container_id:
            async with session_factory() as db:
                await db.execute(
                    update(ScanJob)
                    .where(ScanJob.id == parsed_id)
                    .values(container_id=container_id, last_heartbeat_at=datetime.now(UTC))
                )
                await db.commit()

        if execution_mode == ScanExecutionMode.ORCHESTRATION_TEST:
            result_label = "orchestration_test_succeeded"
            log_message = (
                "[orchestration_test] Pipeline test succeeded — not a security assessment "
                "(0 findings)"
            )
        else:
            result_label = "simulation_no_findings"
            log_message = (
                "[simulation] Simulation mode completed — no real security testing performed "
                "(0 findings)"
            )

        result_summary: dict[str, object] = {
            "mode": execution_mode.value,
            "findings_count": 0,
            "is_security_assessment": False,
            "result_label": result_label,
        }

        async with session_factory() as db:
            job = (
                await db.execute(select(ScanJob).where(ScanJob.id == parsed_id))
            ).scalar_one_or_none()
            if job is None or job.status != ScanStatus.RUNNING:
                return {"job_id": job_id, "status": job.status.value if job else "missing"}

            if job.execution_mode not in {
                ScanExecutionMode.ORCHESTRATION_TEST,
                ScanExecutionMode.SIMULATION,
            }:
                raise NotImplementedError(
                    f"Execution mode '{job.execution_mode.value}' cannot complete without scanner"
                )

            await emit_scan_log(
                db,
                job.id,
                scanner=execution_mode.value,
                level="info",
                message=log_message,
            )
            await db.execute(
                update(ScanJob)
                .where(ScanJob.id == parsed_id)
                .values(result_summary=result_summary)
            )
            try:
                await transition(
                    db,
                    job,
                    ScanStatus.COMPLETED,
                    expected_state=ScanStatus.RUNNING,
                    stage="completed",
                    progress=100,
                    scanner=execution_mode.value,
                    message=log_message,
                )
            except InvalidTransitionError:
                await db.rollback()
                return {"job_id": job_id, "status": "conflict"}

            await AuditService.record(
                db,
                actor_id=job.created_by,
                actor_email="worker@local",
                action="scan.completed",
                target=str(job.id),
                ip="127.0.0.1",
                result=AuditResult.SUCCESS,
                details={
                    "project_id": str(job.project_id),
                    "execution_mode": job.execution_mode.value,
                    "is_security_assessment": False,
                },
            )
            await db.commit()
            await flush_published_events(db)
            return {"job_id": job_id, "status": job.status.value}
    except Exception as exc:
        err_summary = f"{type(exc).__name__}: {exc}"[:500]
        logger.exception("Scan execution failed for job %s", job_id)

        if not owns_execution:
            return {
                "job_id": job_id,
                "status": "failed",
                "error": err_summary,
            }

        try:
            async with session_factory() as db:
                job = (
                    await db.execute(select(ScanJob).where(ScanJob.id == parsed_id))
                ).scalar_one_or_none()
                if job is not None and job.status == ScanStatus.RUNNING:
                    await db.execute(
                        update(ScanJob)
                        .where(ScanJob.id == parsed_id)
                        .values(
                            result_summary={
                                "mode": job.execution_mode.value,
                                "findings_count": 0,
                                "is_security_assessment": False,
                                "error": err_summary,
                            }
                        )
                    )
                    try:
                        await transition(
                            db,
                            job,
                            ScanStatus.FAILED,
                            expected_state=ScanStatus.RUNNING,
                            stage="failed",
                            scanner="worker",
                            message=f"Worker execution failed: {err_summary}",
                            last_dispatch_error=err_summary,
                        )
                        await AuditService.record(
                            db,
                            actor_id=job.created_by,
                            actor_email="worker@local",
                            action="scan.failed",
                            target=str(job.id),
                            ip="127.0.0.1",
                            result=AuditResult.FAILURE,
                            details={"error": err_summary},
                        )
                        await db.commit()
                        await flush_published_events(db)
                    except InvalidTransitionError:
                        await db.rollback()
        except Exception:
            logger.exception("Failed to mark scan job %s as failed", job_id)
        return {"job_id": job_id, "status": "failed", "error": err_summary}
    finally:
        heartbeat_stop.set()
        if heartbeat_task is not None:
            heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat_task

        if owns_execution:
            try:
                await worker.cleanup_job(job_id, container_id=container_id)
            except Exception:
                logger.warning(
                    "Supervisor cleanup failed for job %s",
                    job_id,
                    exc_info=True,
                )

        if owns_engine and engine is not None:
            await engine.dispose()


@celery_app.task(name="app.workers.tasks.run_scan")  # type: ignore[untyped-decorator]
def run_scan(job_id: str) -> dict[str, str]:
    """Celery task for scan execution."""
    return asyncio.run(_execute_scan(job_id))


@worker_ready.connect  # type: ignore[untyped-decorator]
def _reconcile_on_worker_ready(**_kwargs: object) -> None:
    """Mark any scans with stale heartbeats as failed when a Celery worker boots."""
    from app.services.scan_reconciliation import reconcile_stale_scans

    try:
        asyncio.run(reconcile_stale_scans())
    except Exception:
        logger.warning("Worker startup scan reconciliation failed", exc_info=True)
