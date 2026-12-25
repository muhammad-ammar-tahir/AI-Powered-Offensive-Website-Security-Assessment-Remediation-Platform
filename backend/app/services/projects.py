import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthorizedScope, Project, ScanJob, ScanProfile, User
from app.models.enums import (
    AuditResult,
    ProjectStatus,
    ScanDepth,
    ScanProfileName,
    ScanStatus,
    UserRole,
)
from app.repositories.projects import ProjectRepository
from app.schemas.projects import (
    ProjectCreate,
    ProjectUpdate,
    ScanConfigResponse,
    ScanConfigUpdate,
    ScopeUpdate,
    ScopeValidationResponse,
)
from app.security.project_access import (
    require_project_head,
    require_project_owner,
    require_project_write,
)
from app.services.audit import AuditService
from app.services.scope_validation import ScopeValidationService


def url_fingerprint(url: str) -> str:
    """Compute canonical SHA-256 fingerprint of a project target URL."""
    return hashlib.sha256(url.strip().encode("utf-8")).hexdigest()


def approved_scope_snapshot(project: Project, scope: AuthorizedScope) -> dict[str, object]:
    """Capture exactly the authorization checked again by the supervisor."""
    return {
        "scope_id": str(scope.id),
        "approved_by": str(scope.approved_by),
        "approved_at": scope.approved_at.isoformat() if scope.approved_at else None,
        "max_concurrency": scope.max_concurrency,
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


async def active_head(db: AsyncSession, user_id: uuid.UUID | None) -> bool:
    if user_id is None:
        return False
    user = await db.get(User, user_id, populate_existing=True, with_for_update={"read": True})
    return user is not None and user.is_active and user.role == UserRole.HEAD


def exceeds_limits(
    scope: AuthorizedScope, profile: ScanProfile, concurrency: int, duration: int, rate: int,
) -> bool:
    return not (
        0 < concurrency <= min(scope.max_concurrency, profile.concurrency)
        and 0 < duration <= profile.duration_seconds
        and 0 < rate <= profile.rate_limit
    )


async def job_denial_reason(db: AsyncSession, job: ScanJob) -> str | None:
    """Revalidate persisted authority under the same project lock as edits."""
    project = await ProjectRepository.get_by_id(db, job.project_id, for_update=True)
    if project is None or project.status != ProjectStatus.ACTIVE:
        return "project_inactive"
    scope = await ProjectRepository.get_scope(db, job.project_id, for_update=True)
    if (
        scope is None or not scope.approved or scope.revision < 1
        or scope.approved_at is None or scope.approved_by is None
        or scope.approved_url_fingerprint != url_fingerprint(project.url)
        or job.scope_snapshot != approved_scope_snapshot(project, scope)
    ):
        return "approval_changed"
    for user_id in {job.created_by, scope.approved_by}:
        if not await active_head(db, user_id):
            return "role_revoked"
    profile = await ProjectRepository.get_scan_config(db, job.project_id)
    if profile is None or profile.id != job.profile_id:
        return "configuration_changed"
    if exceeds_limits(scope, profile, job.concurrency, job.duration_seconds, job.rate_limit):
        return "limit_reduced"
    # Serialize the sum with new claims through the project row lock above.
    other = await db.scalar(
        select(func.sum(ScanJob.concurrency)).where(
            ScanJob.project_id == project.id, ScanJob.id != job.id,
            ScanJob.status == ScanStatus.RUNNING,
        )
    )
    if job.concurrency + (other or 0) > min(scope.max_concurrency, profile.concurrency):
        return "limit_reduced"
    if not set(job.modules).issubset(profile.modules):
        return "configuration_changed"
    if job.depth == ScanDepth.DEEP or job.profile == ScanProfileName.ACTIVE:
        consent = job.config_snapshot or {}
        if (
            not job.acknowledge_risk or consent.get("acknowledgeRisk") is not True
            or consent.get("confirmed") is not True
            or consent.get("profileUpdatedAt") != profile.updated_at.isoformat()
            or consent.get("depth") != job.depth.value
            or consent.get("profile") != job.profile.value
            or consent.get("modules") != job.modules
            or consent.get("concurrency") != job.concurrency
            or consent.get("durationSeconds") != job.duration_seconds
            or consent.get("rateLimit") != job.rate_limit
        ):
            return "consent_stale"
    start = job.started_at or job.created_at
    if start is None or datetime.now(UTC) >= start + timedelta(seconds=job.duration_seconds):
        return "budget_expired"
    return None


def _to_scan_config_response(cfg: ScanProfile) -> ScanConfigResponse:
    assert cfg.project_id is not None
    return ScanConfigResponse(
        id=cfg.id,
        project_id=cfg.project_id,
        depth=cfg.depth,
        profile=cfg.name,
        modules=cfg.modules,
        concurrency=cfg.concurrency,
        durationSeconds=cfg.duration_seconds,
        rateLimit=cfg.rate_limit,
        created_at=cfg.created_at,
        updated_at=cfg.updated_at,
    )


class ProjectService:
    """Business logic for projects, authorized scope, and assessment configuration."""

    def __init__(self, validator: ScopeValidationService | None = None) -> None:
        self._validator = validator or ScopeValidationService()

    async def list_projects(
        self,
        db: AsyncSession,
        *,
        page: int,
        page_size: int,
        environment: str | None,
        status_filter: ProjectStatus | None,
        search: str | None,
        accessible_user_id: uuid.UUID | None = None,
    ) -> tuple[list[Project], int]:
        return await ProjectRepository.list_paginated(
            db,
            page=page,
            page_size=page_size,
            environment=environment,
            status=status_filter,
            search=search,
            accessible_user_id=accessible_user_id,
        )

    async def get_project_or_404(
        self, db: AsyncSession, project_id: uuid.UUID, *, for_update: bool = False
    ) -> Project:
        project = await ProjectRepository.get_by_id(db, project_id, for_update=for_update)
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        return project

    async def _check_assignment(
        self, db: AsyncSession, actor: User, owner_id: uuid.UUID | None
    ) -> None:
        await require_project_head(actor)
        if owner_id is not None:
            owner = await db.get(User, owner_id)
            if owner is None or not owner.is_active:
                raise HTTPException(status_code=422, detail="Invalid project owner")

    async def create_project(
        self,
        db: AsyncSession,
        *,
        payload: ProjectCreate,
        actor: User,
        client_ip: str,
    ) -> Project:
        if payload.owner_id is not None and payload.owner_id != actor.id:
            await self._check_assignment(db, actor, payload.owner_id)
        project = await ProjectRepository.create(
            db,
            name=payload.name.strip(),
            url=str(payload.url),
            environment=payload.environment.strip(),
            description=payload.description,
            owner_id=payload.owner_id or actor.id,
        )
        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="project.created",
            target=str(project.id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
            details={"name": project.name, "url": project.url},
        )
        await db.commit()
        await db.refresh(project)
        return project

    async def update_project(
        self,
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        payload: ProjectUpdate,
        actor: User,
        client_ip: str,
    ) -> Project:
        project = await self.get_project_or_404(db, project_id, for_update=True)
        await require_project_write(db, actor, project)
        updates = payload.model_dump(exclude_unset=True)
        if "owner_id" in updates:
            await self._check_assignment(db, actor, payload.owner_id)
        if "url" in updates or "status" in updates:
            require_project_owner(actor, project)
        previous = (project.url, project.owner_id, project.status)
        if "name" in updates and updates["name"] is not None:
            project.name = str(updates["name"]).strip()
        if "url" in updates and updates["url"] is not None:
            new_url = str(updates["url"])
            if new_url != project.url:
                project.url = new_url
        if "environment" in updates and updates["environment"] is not None:
            project.environment = str(updates["environment"]).strip()
        if "description" in updates:
            project.description = updates["description"]
        if "owner_id" in updates:
            project.owner_id = updates["owner_id"]
        if "status" in updates and updates["status"] is not None:
            project.status = updates["status"]

        if previous != (project.url, project.owner_id, project.status):
            scope = await ProjectRepository.get_scope(db, project.id, for_update=True)
            if scope is not None:
                ProjectRepository.invalidate_approval(scope)

        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="project.updated",
            target=str(project.id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
            details={"fields": sorted(updates.keys())},
        )
        await db.commit()
        await db.refresh(project)
        return project

    async def archive_project(
        self,
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        actor: User,
        client_ip: str,
    ) -> Project:
        project = await self.get_project_or_404(db, project_id, for_update=True)
        require_project_owner(actor, project)
        if project.status != ProjectStatus.ARCHIVED:
            project.status = ProjectStatus.ARCHIVED
            scope = await ProjectRepository.get_scope(db, project.id, for_update=True)
            if scope is not None:
                ProjectRepository.invalidate_approval(scope)
        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="project.archived",
            target=str(project.id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
        )
        await db.commit()
        await db.refresh(project)
        return project

    async def get_scope(self, db: AsyncSession, project_id: uuid.UUID) -> AuthorizedScope:
        await self.get_project_or_404(db, project_id)
        scope = await ProjectRepository.get_scope(db, project_id)
        if scope is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Authorized scope not configured for project",
            )
        return scope

    async def update_scope(
        self,
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        payload: ScopeUpdate,
        actor: User,
        client_ip: str,
    ) -> AuthorizedScope:
        project = await self.get_project_or_404(db, project_id, for_update=True)
        require_project_owner(actor, project)
        if payload.allow_private:
            await require_project_head(actor)
        scope = await ProjectRepository.upsert_scope(
            db,
            project_id=project.id,
            domains=payload.domains,
            cidrs=payload.cidrs,
            ports=payload.ports,
            paths=payload.paths,
            allow_private=payload.allow_private,
        )
        summary_parts = []
        if payload.domains:
            summary_parts.append(", ".join(payload.domains[:2]))
        if payload.cidrs:
            summary_parts.append(", ".join(payload.cidrs[:2]))
        project.scope_summary = " | ".join(summary_parts) if summary_parts else project.url

        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="scope.updated",
            target=str(project.id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
            details={"domains": len(payload.domains), "cidrs": len(payload.cidrs)},
        )
        await db.refresh(scope)
        await db.commit()
        return scope

    async def validate_scope(
        self,
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        allow_private: bool,
        actor: User,
        client_ip: str,
    ) -> ScopeValidationResponse:
        project = await self.get_project_or_404(db, project_id)
        scope = await ProjectRepository.get_scope(db, project_id)
        if scope is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Authorized scope not configured for project",
            )

        await require_project_write(db, actor, project)
        if allow_private:
            await require_project_head(actor)
        result = await self._validator.validate(
            project_url=project.url,
            domains=scope.domains,
            cidrs=scope.cidrs,
            ports=scope.ports,
            allow_private=allow_private,
        )
        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="scope.validated",
            target=str(project.id),
            ip=client_ip,
            result=AuditResult.SUCCESS if result.valid else AuditResult.FAILURE,
            details={"valid": result.valid, "errors": result.errors},
        )
        await db.commit()
        return result

    async def approve_scope(
        self,
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        allow_private: bool,
        actor: User,
        client_ip: str,
        expected_revision: int | None = None,
    ) -> AuthorizedScope:
        await require_project_head(actor)
        project = await self.get_project_or_404(db, project_id)
        scope = await ProjectRepository.get_scope(db, project_id)
        if scope is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Authorized scope not configured for project",
            )

        # Resolve outside the write locks. The saved revision covers every scope edit.
        validated = (project.url, scope.id, scope.revision)
        if expected_revision is not None and expected_revision != scope.revision:
            raise HTTPException(status_code=409, detail="Scope changed. Review before approving.")
        validation = await self._validator.validate(
            project_url=project.url,
            domains=scope.domains,
            cidrs=scope.cidrs,
            ports=scope.ports,
            allow_private=allow_private,
        )
        if not validation.valid:
            await AuditService.record(
                db,
                actor_id=actor.id,
                actor_email=actor.email,
                action="scope.approved",
                target=str(project.id),
                ip=client_ip,
                result=AuditResult.FAILURE,
                details={"errors": validation.errors},
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={"message": "Scope validation failed", "errors": validation.errors},
            )

        # All writers take the project lock first, then reload the scope from PostgreSQL.
        project = await self.get_project_or_404(db, project_id, for_update=True)
        scope = await ProjectRepository.get_scope(db, project_id, for_update=True)
        if scope is None or validated != (project.url, scope.id, scope.revision):
            raise HTTPException(status_code=409, detail="Scope changed. Review before approving.")
        await db.refresh(actor, ["role", "is_active"], with_for_update={"read": True})
        if not actor.is_active:
            raise HTTPException(status_code=403, detail="Inactive user")
        await require_project_head(actor)
        await ProjectRepository.approve_scope(
            db,
            scope=scope,
            approved_by=actor.id,
            approved_at=datetime.now(UTC),
            allow_private=allow_private,
            approved_url_fingerprint=url_fingerprint(project.url),
        )
        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="scope.approved",
            target=str(project.id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
        )
        await db.refresh(scope)
        await db.commit()
        return scope

    async def get_scan_config(self, db: AsyncSession, project_id: uuid.UUID) -> ScanConfigResponse:
        await self.get_project_or_404(db, project_id)
        cfg = await ProjectRepository.get_scan_config(db, project_id)
        if cfg is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Scan configuration not found for project",
            )
        return _to_scan_config_response(cfg)

    async def update_scan_config(
        self,
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        payload: ScanConfigUpdate,
        actor: User,
        client_ip: str,
        expected_updated_at: datetime | None = None,
    ) -> ScanConfigResponse:
        await require_project_head(actor)
        # Serialize even the first save, when there is no profile row to lock.
        await self.get_project_or_404(db, project_id, for_update=True)
        cfg = await ProjectRepository.upsert_scan_config(
            db,
            project_id=project_id,
            expected_updated_at=expected_updated_at,
            depth=payload.depth,
            profile=payload.profile,
            modules=payload.modules,
            concurrency=payload.concurrency,
            duration_seconds=payload.durationSeconds,
            rate_limit=payload.rateLimit,
        )
        if cfg is None:
            raise HTTPException(
                status_code=409, detail="Assessment settings changed. Reload before saving."
            )
        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="scan_config.updated",
            target=str(project_id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
            details={
                "depth": payload.depth.value,
                "profile": payload.profile.value,
                "module_count": len(payload.modules),
                "concurrency": payload.concurrency,
                "durationSeconds": payload.durationSeconds,
                "rateLimit": payload.rateLimit,
            },
        )
        await db.refresh(cfg)
        response = _to_scan_config_response(cfg)
        await db.commit()
        return response
