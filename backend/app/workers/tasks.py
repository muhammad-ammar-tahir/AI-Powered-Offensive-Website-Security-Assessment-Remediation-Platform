import asyncio
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable

from celery.signals import worker_ready
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.models import ScanJob
from app.models.enums import AuditResult, ScanExecutionMode, ScanStatus
from app.repositories.scans import ScanRepository
from app.services.audit import AuditService
from app.services.projects import job_denial_reason
from app.services.scan_cleanup import process_pending_cleanup
from app.services.scan_reconciliation import RECOVERY_BATCH_SIZE, reconcile_stale_scans
from app.services.scan_state import (
    InvalidTransitionError,
    emit_scan_log,
    flush_published_events,
    transition,
)
from app.services.worker_supervisor import (
    ContainerSpawnRequest,
    LocalPipelineSupervisor,
    ScanWorker,
    offline_evidence,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

HEARTBEAT_INTERVAL_SECONDS = 5.0


@celery_app.task(name="app.workers.tasks.health_check")  # type: ignore[untyped-decorator]
def health_check() -> dict[str, str]:
    """Verify worker liveness and return readiness payload."""
    return {"status": "worker_ready"}


async def _stop_if_revoked(db: AsyncSession, job: ScanJob) -> bool:
    """Stop atomically with the reason and cleanup obligation. Never gate cleanup."""
    reason = await job_denial_reason(db, job)
    if not reason:
        return False
    await transition(
        db, job, ScanStatus.ABORTED, expected_state=job.status, worker_id=job.worker_id,
        stage="authorization_revoked", scanner="policy", message=f"Job stopped: {reason}",
    )
    await AuditService.record(
        db, actor_id=job.created_by, actor_email="worker@local", action="scan.denied",
        target=str(job.id), result=AuditResult.FAILURE, ip="127.0.0.1",
        details={"project_id": str(job.project_id), "reason": reason},
    )
    await db.commit()
    await flush_published_events(db)
    return True


async def _heartbeat_loop(
    session_factory: async_sessionmaker[AsyncSession],
    job_id: uuid.UUID,
    worker_id: str,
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
                job = await db.get(ScanJob, job_id)
                if job is None or job.status != ScanStatus.RUNNING or job.worker_id != worker_id:
                    return
                if await _stop_if_revoked(db, job):
                    return
                if not await ScanRepository.record_heartbeat(db, job_id, worker_id):
                    return
                await db.commit()
        except Exception:
            logger.warning("Heartbeat update failed for job %s", job_id, exc_info=True)


class FixtureHandoffError(Exception):
    """A fixture did not acknowledge the handoff."""


async def _offline_result(
    mode: ScanExecutionMode, job_id: str, supervisor: LocalPipelineSupervisor | None = None,
    receipt: Callable[[str, bool], Awaitable[None]] | None = None,
) -> tuple[dict[str, object], str]:
    """Pure fixture work between lifecycle transactions. Never receives a target."""
    if mode == ScanExecutionMode.SIMULATION:
        label = "simulation_no_findings"
        message = "Local simulation completed"
    elif mode == ScanExecutionMode.ORCHESTRATION_TEST:
        worker = supervisor if supervisor is not None else LocalPipelineSupervisor()
        if not isinstance(worker, LocalPipelineSupervisor):
            raise ValueError("Only an in-memory pipeline supervisor is allowed")
        try:
            reply = await worker.spawn(ContainerSpawnRequest(job_id=job_id))
            if not isinstance(reply, dict) or reply != {
                "status": "created", "container_id": f"fixture-{job_id}",
            }:
                raise ValueError("Invalid pipeline fixture response")
            fixture_id = reply["container_id"]
        except Exception:
            with contextlib.suppress(Exception):
                await worker.cleanup_job(job_id, container_id=None)
            raise FixtureHandoffError from None
        try:
            if receipt:
                await receipt(fixture_id, False)
        finally:
            cleanup = await worker.cleanup_job(job_id, container_id=fixture_id)
        if cleanup != {"container": "removed", "rules": "none"}:
            raise ValueError("Unconfirmed pipeline fixture cleanup")
        if receipt:
            await receipt(fixture_id, True)
        label = "orchestration_test_succeeded"
        message = "Local pipeline fixture completed with a fake supervisor"
    else:
        raise NotImplementedError("Real scanner backend is not registered yet")
    return {
        "mode": mode.value,
        **offline_evidence(mode),
        "findings_count": 0,
        "result_label": label,
    }, f"{message}. No security assessment performed. Coverage unavailable."


async def _execute_scan(
    job_id: str,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    scan_worker: LocalPipelineSupervisor | None = None,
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
    worker_id = f"local:{uuid.uuid4().hex}"
    owns_execution = False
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
                if execution_mode != ScanExecutionMode.REAL and await _stop_if_revoked(db, job):
                    return {"job_id": job_id, "status": job.status.value}
                await transition(
                    db,
                    job,
                    ScanStatus.RUNNING,
                    expected_state=ScanStatus.QUEUED,
                    stage=execution_mode.value,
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
                    worker_id=worker_id,
                    level="info",
                    message=(
                        "Loading local simulation fixture"
                        if execution_mode == ScanExecutionMode.SIMULATION
                        else "Checking the in-memory pipeline supervisor"
                    ),
                )
            await db.commit()
            owns_execution = True
            await flush_published_events(db)

        if execution_mode != ScanExecutionMode.REAL:
            # The claim committed before event delivery. Do not reuse its authorization.
            async with session_factory() as db:
                job = (await db.execute(select(ScanJob).where(
                    ScanJob.id == parsed_id, ScanJob.worker_id == worker_id,
                ))).scalar_one_or_none()
                if job is None or job.status != ScanStatus.RUNNING:
                    return {"job_id": job_id, "status": job.status.value if job else "missing"}
                if await _stop_if_revoked(db, job):
                    return {"job_id": job_id, "status": job.status.value}

        if execution_mode == ScanExecutionMode.ORCHESTRATION_TEST:
            heartbeat_task = asyncio.create_task(
                _heartbeat_loop(
                    session_factory, parsed_id, worker_id, heartbeat_interval, heartbeat_stop
                )
            )

        async def receipt(fixture_id: str, released: bool) -> None:
            async with session_factory() as db:
                await ScanRepository.record_fixture_handoff(
                    db, parsed_id, worker_id, fixture_id, released=released,
                )
                await db.commit()

        result_summary, log_message = await _offline_result(
            execution_mode, job_id, scan_worker, receipt,
        )

        async with session_factory() as db:
            job = (
                await db.execute(select(ScanJob).where(ScanJob.id == parsed_id))
            ).scalar_one_or_none()
            if job is None or job.status != ScanStatus.RUNNING:
                return {"job_id": job_id, "status": job.status.value if job else "missing"}

            if job.execution_mode != execution_mode:
                raise NotImplementedError(
                    f"Execution mode '{job.execution_mode.value}' cannot complete without scanner"
                )

            try:
                if await _stop_if_revoked(db, job):
                    return {"job_id": job_id, "status": job.status.value}
                await emit_scan_log(
                    db, job.id, worker_id=worker_id, scanner=execution_mode.value,
                    level="info", message=log_message,
                )
                await transition(
                    db,
                    job,
                    ScanStatus.COMPLETED,
                    expected_state=ScanStatus.RUNNING,
                    stage="completed",
                    worker_id=worker_id,
                    result_summary=result_summary,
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
                    **offline_evidence(job.execution_mode),
                },
            )
            await db.commit()
            await flush_published_events(db)
            return {"job_id": job_id, "status": job.status.value}
    except Exception as exc:
        err_summary = "Worker execution could not be verified"
        if isinstance(exc, FixtureHandoffError):
            err_summary = "Supervisor unreachable or handoff unconfirmed"
        elif (
            isinstance(exc, NotImplementedError) and owns_execution
            and execution_mode == ScanExecutionMode.REAL
        ):
            err_summary = "NotImplementedError: Real scanner backend is not registered yet"
        logger.warning("Scan execution failed for job %s", job_id)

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
                if job is not None and job.status == ScanStatus.ABORTED:
                    return {"job_id": job_id, "status": job.status.value}
                if job is not None and job.status == ScanStatus.RUNNING:
                    try:
                        await transition(
                            db,
                            job,
                            ScanStatus.FAILED,
                            expected_state=ScanStatus.RUNNING,
                            stage="failed",
                            worker_id=worker_id,
                            result_summary={
                                "mode": job.execution_mode.value,
                                "findings_count": 0,
                                **offline_evidence(job.execution_mode),
                                "error": err_summary,
                            },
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
                            details={
                                "project_id": str(job.project_id),
                                "execution_mode": job.execution_mode.value,
                                **offline_evidence(job.execution_mode),
                            },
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

        if owns_engine and engine is not None:
            await engine.dispose()


@celery_app.task(name="app.workers.tasks.run_scan")  # type: ignore[untyped-decorator]
def run_scan(job_id: str) -> dict[str, str]:
    """Celery task for scan execution."""
    return asyncio.run(_execute_scan(job_id))


@worker_ready.connect  # type: ignore[untyped-decorator]
def _reconcile_on_worker_ready(**_kwargs: object) -> None:
    """Mark any scans with stale heartbeats as failed when a Celery worker boots."""

    try:
        asyncio.run(reconcile_stale_scans(defer_cleanup=True))
    except Exception:
        logger.warning("Worker startup scan reconciliation failed", exc_info=True)


CLEANUP_BATCH_SIZE = RECOVERY_BATCH_SIZE


async def cleanup_tick(factory: async_sessionmaker[AsyncSession], worker: ScanWorker) -> int:
    """Recover abandoned claims, then commit each due record independently."""
    await reconcile_stale_scans(
        session_factory=factory, defer_cleanup=True, limit=CLEANUP_BATCH_SIZE,
    )
    processed = 0
    for _ in range(CLEANUP_BATCH_SIZE):
        async with factory() as db:
            result = await process_pending_cleanup(db, scan_worker=worker)
            if result == "no_pending_cleanup":
                break
            await db.commit()
            processed += 1
    return processed


async def _cleanup_once() -> int:
    engine = create_async_engine(get_settings().DATABASE_URL)
    try:
        async with asyncio.timeout(75):
            return await cleanup_tick(
                async_sessionmaker(engine, expire_on_commit=False), ScanWorker(),
            )
    finally:
        await engine.dispose()


@celery_app.task(  # type: ignore[untyped-decorator]
    name="app.workers.tasks.cleanup_due", ignore_result=True, time_limit=85,
)
def cleanup_due() -> None:
    asyncio.run(_cleanup_once())
