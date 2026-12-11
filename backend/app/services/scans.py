import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthorizedScope, ScanEvent, ScanJob, ScanProfile, User
from app.models.enums import AuditResult, ScanDepth, ScanProfileName, ScanStatus
from app.repositories.projects import ProjectRepository
from app.repositories.scans import ScanRepository
from app.schemas.scans import ScanLaunchRequest
from app.services.audit import AuditService
from app.services.scan_state import InvalidTransitionError, transition
from app.workers.tasks import run_scan


class ScanLaunchService:
    """Business/Object boundary guard and lifecycle orchestration for scan jobs."""

    @staticmethod
    async def assert_can_launch_scan(
        db: AsyncSession,
        project_id: uuid.UUID,
    ) -> tuple[AuthorizedScope, ScanProfile]:
        """Enforce that project has an approved scope AND a configured scan profile."""
        project = await ProjectRepository.get_by_id(db, project_id)
        if project is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

        scope = await ProjectRepository.get_scope(db, project_id)
        if scope is None or not scope.approved:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot launch scan: authorized scope is not approved",
            )

        scan_config = await ProjectRepository.get_scan_config(db, project_id)
        if scan_config is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot launch scan: scan configuration is missing",
            )

        return scope, scan_config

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
        _, scan_config = await ScanLaunchService.assert_can_launch_scan(db, project_id)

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

        job = await ScanRepository.create_job(
            db,
            project_id=project_id,
            profile_id=scan_config.id,
            created_by=actor.id,
            depth=payload.depth,
            profile=payload.profile,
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

        run_scan.delay(str(job.id))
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

        try:
            await transition(
                db,
                job,
                ScanStatus.ABORTED,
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
        await db.refresh(job)
        return job

    @staticmethod
    async def get_scan_detail(
        db: AsyncSession,
        *,
        job_id: uuid.UUID,
        page: int,
        page_size: int,
    ) -> tuple[ScanJob, list[ScanEvent], int]:
        job = await ScanRepository.get_job_by_id(db, job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan job not found")
        events, total = await ScanRepository.list_events_paginated(
            db, job_id, page=page, page_size=page_size
        )
        return job, events, total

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
