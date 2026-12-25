import ipaddress
import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_job_runtime
from app.core.config import get_settings
from app.models import AuthorizedScope, Project, ScanEvent, ScanJob, ScanProfile, User
from app.models.enums import (
    AuditResult,
    ProjectStatus,
    ScanDepth,
    ScanExecutionMode,
    ScanProfileName,
    ScanStatus,
)
from app.repositories.projects import ProjectRepository
from app.repositories.scans import ScanRepository
from app.schemas.scans import ScanLaunchRequest
from app.security.project_access import require_project_head
from app.security.scope_policy import classify_network
from app.services.audit import AuditService
from app.services.projects import (
    active_head,
    approved_scope_snapshot,
    exceeds_limits,
    url_fingerprint,
)
from app.services.scan_cleanup import cleanup_after_commit
from app.services.scan_state import InvalidTransitionError, flush_published_events, transition
from app.services.worker_supervisor import ScanWorker, offline_evidence

if not get_settings().local_only:
    from app.workers.tasks import run_scan

logger = logging.getLogger(__name__)


class ScanLaunchService:
    """Business/Object boundary guard and lifecycle orchestration for scan jobs."""

    @staticmethod
    async def assert_can_launch_scan(
        db: AsyncSession,
        project_id: uuid.UUID,
    ) -> tuple[AuthorizedScope, ScanProfile, Project]:
        """Enforce active project, approved & fresh scope, private policy, and scan config."""
        project = await ProjectRepository.get_by_id(db, project_id, for_update=True)
        if project is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

        if project.status in {ProjectStatus.ARCHIVED, ProjectStatus.PAUSED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot launch scan: project is {project.status.value}",
            )

        scope = await ProjectRepository.get_scope(db, project_id, for_update=True)
        if (
            scope is None or not scope.approved or scope.approved_by is None
            or scope.approved_at is None or scope.revision < 1
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot launch scan: authorized scope is not approved",
            )

        if scope.approved_url_fingerprint != url_fingerprint(project.url):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot launch scan: project URL changed after scope approval",
            )

        for raw_cidr in scope.cidrs:
            try:
                kind = classify_network(ipaddress.ip_network(raw_cidr.strip(), strict=False))
            except ValueError:
                raise HTTPException(status_code=422, detail="Invalid approved network") from None
            if kind == "blocked" or (kind == "private" and not scope.allow_private):
                raise HTTPException(status_code=422, detail="Network outside approved policy")

        scan_config = await ProjectRepository.get_scan_config(db, project_id)
        if scan_config is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot launch scan: scan configuration is missing",
            )

        return scope, scan_config, project

    @staticmethod
    async def launch_scan(
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        payload: ScanLaunchRequest,
        confirm_risky_header: str | None,
        actor: User,
        client_ip: str,
    ) -> ScanJob:
        require_job_runtime()
        await require_project_head(actor)
        if payload.execution_mode == ScanExecutionMode.REAL:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Real scanner backend is not registered yet; "
                    "use 'orchestration_test' or 'simulation'"
                ),
            )

        scope, scan_config, project = await ScanLaunchService.assert_can_launch_scan(db, project_id)

        if not await active_head(db, actor.id) or not await active_head(db, scope.approved_by):
            raise HTTPException(status_code=403, detail="Authorization revoked")
        is_risky = payload.depth == ScanDepth.DEEP or payload.profile == ScanProfileName.ACTIVE
        if is_risky and (
            (confirm_risky_header or "").strip().lower() != "yes" or not payload.acknowledgeRisk
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Active or deep assessments require X-Confirm-Risky: yes header "
                    "and acknowledgeRisk: true"
                ),
            )

        if payload.concurrency > scope.max_concurrency:
            raise HTTPException(status_code=422, detail="Concurrency exceeds approved scope limit")

        if exceeds_limits(
            scope, scan_config, payload.concurrency, payload.durationSeconds, payload.rateLimit,
        ) or not set(payload.modules).issubset(scan_config.modules):
            raise HTTPException(status_code=409, detail="Project limits changed. Reload settings.")

        active = await ScanRepository.active_jobs(db, project_id)
        if any(
            job.execution_mode == payload.execution_mode
            and job.depth == payload.depth
            and job.profile == payload.profile
            and set(job.modules) == set(payload.modules)
            and job.concurrency == payload.concurrency
            and job.duration_seconds == payload.durationSeconds
            and job.rate_limit == payload.rateLimit
            for job in active
        ):
            raise HTTPException(status_code=409, detail="This job is already queued or running")
        if sum(job.concurrency for job in active) + payload.concurrency > min(
            scope.max_concurrency, scan_config.concurrency,
        ):
            raise HTTPException(status_code=409, detail="Project concurrency limit reached")

        scope_snapshot = approved_scope_snapshot(project, scope)
        config_snapshot: dict[str, object] = {
            "execution_path": offline_evidence(payload.execution_mode)["execution_path"],
            "depth": payload.depth.value,
            "profile": payload.profile.value,
            "modules": list(payload.modules),
            "concurrency": payload.concurrency,
            "durationSeconds": payload.durationSeconds,
            "rateLimit": payload.rateLimit,
            "acknowledgeRisk": payload.acknowledgeRisk,
            "confirmed": is_risky and payload.acknowledgeRisk,
            "profileUpdatedAt": scan_config.updated_at.isoformat(),
        }

        job = await ScanRepository.create_job(
            db,
            project_id=project_id,
            profile_id=scan_config.id,
            created_by=actor.id,
            depth=payload.depth,
            profile=payload.profile,
            execution_mode=payload.execution_mode,
            modules=list(payload.modules),
            concurrency=payload.concurrency,
            duration_seconds=payload.durationSeconds,
            rate_limit=payload.rateLimit,
            acknowledge_risk=payload.acknowledgeRisk,
            dispatch_attempts=1,
            scope_snapshot=scope_snapshot,
            config_snapshot=config_snapshot,
        )
        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="scan.started",
            target=str(job.id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
            details={
                "project_id": str(project_id),
                "execution_mode": job.execution_mode.value,
                **offline_evidence(job.execution_mode),
                "depth": payload.depth.value,
                "profile": payload.profile.value,
            },
        )
        await db.commit()
        await db.refresh(job)

        try:
            run_scan.delay(str(job.id))
        except Exception as exc:
            # Broker exceptions can contain credentials. Store only a safe category.
            err_msg = (
                "Redis broker connection refused"
                if isinstance(exc, ConnectionRefusedError)
                else "Queue dispatch failed"
            )
            try:
                await transition(
                    db,
                    job,
                    ScanStatus.FAILED,
                    expected_state=ScanStatus.QUEUED,
                    stage="dispatch_failed",
                    scanner="controller",
                    message=f"Scan dispatch failed: {err_msg}",
                    last_dispatch_error=err_msg,
                )
                await AuditService.record(
                    db,
                    actor_id=actor.id,
                    actor_email=actor.email,
                    action="scan.dispatch_failed",
                    target=str(job.id),
                    ip=client_ip,
                    result=AuditResult.FAILURE,
                    details={
                        "project_id": str(project_id),
                        "execution_mode": job.execution_mode.value,
                        **offline_evidence(job.execution_mode),
                    },
                )
                await db.commit()
                await flush_published_events(db)
            except Exception:
                logger.exception("Failed to transition scan job %s after dispatch error", job.id)
                await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Failed to dispatch scan job: {err_msg}",
            ) from None

        return job

    @staticmethod
    async def cancel_scan(
        db: AsyncSession,
        *,
        job_id: uuid.UUID,
        actor: User,
        client_ip: str,
    ) -> ScanJob:
        require_job_runtime()
        await require_project_head(actor)
        if not await active_head(db, actor.id):
            raise HTTPException(status_code=403, detail="Authorization revoked")
        job = await ScanRepository.get_job_by_id(db, job_id, for_update=True)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan job not found")

        if job.status == ScanStatus.ABORTED:
            return job

        try:
            await transition(
                db,
                job,
                ScanStatus.ABORTED,
                expected_state=job.status,
                stage="aborted",
                scanner="controller",
                message=f"Scan aborted by {actor.email}",
            )
        except InvalidTransitionError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="scan.aborted",
            target=str(job.id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
            details={
                "project_id": str(job.project_id),
                "execution_mode": job.execution_mode.value,
                **offline_evidence(job.execution_mode),
            },
        )
        await db.commit()
        await flush_published_events(db)

        if job.is_local_fixture:
            return job
        try:
            await cleanup_after_commit(db, job.id, ScanWorker())
        except Exception:
            logger.warning(
                "Supervisor cleanup failed during cancel for job %s", job.id
            )

        return job

    @staticmethod
    async def get_scan_detail(
        db: AsyncSession,
        *,
        job_id: uuid.UUID,
        page: int,
        page_size: int,
        cursor: str | None = None,
    ) -> tuple[ScanJob, list[ScanEvent], int, str | None]:
        job = await ScanRepository.get_job_by_id(db, job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan job not found")
        try:
            events, total, next_cursor = await ScanRepository.list_events_paginated(
                db, job_id, page=page, page_size=page_size, cursor=cursor
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid scan event cursor",
            ) from exc
        return job, events, total, next_cursor

    @staticmethod
    async def list_scans(db: AsyncSession, *, actor: User) -> list[ScanJob]:
        return await ScanRepository.list_for_user(db, actor)

    @staticmethod
    async def get_dashboard_summary(db: AsyncSession, *, actor: User) -> dict[str, int]:
        jobs = await ScanRepository.list_for_user(db, actor)
        return {
            "real_completed_scans": sum(
                1
                for j in jobs
                if j.status == ScanStatus.COMPLETED
                and j.execution_mode == ScanExecutionMode.REAL
            ),
            "orchestration_test_completed_scans": sum(
                1
                for j in jobs
                if j.status == ScanStatus.COMPLETED
                and j.execution_mode == ScanExecutionMode.ORCHESTRATION_TEST
            ),
            "simulation_completed_scans": sum(
                1
                for j in jobs
                if j.status == ScanStatus.COMPLETED
                and j.execution_mode == ScanExecutionMode.SIMULATION
            ),
            "running_scans": sum(1 for j in jobs if j.status == ScanStatus.RUNNING),
            "queued_scans": sum(1 for j in jobs if j.status == ScanStatus.QUEUED),
        }

    @staticmethod
    async def list_project_scans(
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
    ) -> list[ScanJob]:
        project = await ProjectRepository.get_by_id(db, project_id, for_update=True)
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        return await ScanRepository.list_by_project(db, project_id)
