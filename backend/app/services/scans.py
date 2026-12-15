import ipaddress
import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.security.scope_policy import _is_private_network
from app.services.audit import AuditService
from app.services.projects import url_fingerprint
from app.services.scan_state import InvalidTransitionError, flush_published_events, transition
from app.services.worker_supervisor import ScanWorker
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
        project = await ProjectRepository.get_by_id(db, project_id)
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

        scope = await ProjectRepository.get_scope(db, project_id)
        if scope is None or not scope.approved:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot launch scan: authorized scope is not approved",
            )

        if scope.approved_url_fingerprint != url_fingerprint(project.url):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot launch scan: project URL changed after scope approval",
            )

        if not scope.allow_private:
            for raw_cidr in scope.cidrs:
                try:
                    net = ipaddress.ip_network(raw_cidr.strip(), strict=False)
                    if _is_private_network(net):
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="Private CIDR target requires explicit allow_private approval",
                        )
                except ValueError:
                    continue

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
        if payload.execution_mode == ScanExecutionMode.REAL:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Real scanner backend is not registered yet; "
                    "use 'orchestration_test' or 'simulation'"
                ),
            )

        scope, scan_config, project = await ScanLaunchService.assert_can_launch_scan(db, project_id)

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

        scope_snapshot: dict[str, object] = {
            "project_url": project.url,
            "domains": list(scope.domains),
            "cidrs": list(scope.cidrs),
            "ports": list(scope.ports),
            "paths": list(scope.paths),
            "allow_private": scope.allow_private,
            "revision": scope.revision,
            "approved": scope.approved,
            "approved_url_fingerprint": scope.approved_url_fingerprint,
        }
        config_snapshot: dict[str, object] = {
            "depth": payload.depth.value,
            "profile": payload.profile.value,
            "modules": list(payload.modules),
            "concurrency": payload.concurrency,
            "durationSeconds": payload.durationSeconds,
            "rateLimit": payload.rateLimit,
            "acknowledgeRisk": payload.acknowledgeRisk,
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
                "depth": payload.depth.value,
                "profile": payload.profile.value,
            },
        )
        await db.commit()
        await db.refresh(job)

        try:
            run_scan.delay(str(job.id))
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"[:500]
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
                    details={"error": err_msg},
                )
                await db.commit()
                await flush_published_events(db)
            except Exception:
                logger.exception("Failed to transition scan job %s after dispatch error", job.id)
                await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Failed to dispatch scan job: {err_msg}",
            ) from exc

        return job

    @staticmethod
    async def cancel_scan(
        db: AsyncSession,
        *,
        job_id: uuid.UUID,
        actor: User,
        client_ip: str,
    ) -> ScanJob:
        job = await ScanRepository.get_job_by_id(db, job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan job not found")

        container_id = job.container_id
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
            details={"project_id": str(job.project_id)},
        )
        await db.commit()
        await flush_published_events(db)
        await db.refresh(job)

        try:
            await ScanWorker().cleanup_job(str(job.id), container_id=container_id)
        except Exception:
            logger.warning(
                "Supervisor cleanup failed during cancel for job %s", job.id, exc_info=True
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
        project = await ProjectRepository.get_by_id(db, project_id)
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        return await ScanRepository.list_by_project(db, project_id)
