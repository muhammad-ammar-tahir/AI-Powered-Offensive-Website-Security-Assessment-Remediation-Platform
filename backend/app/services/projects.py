import hashlib
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthorizedScope, Project, ScanProfile, User
from app.models.enums import AuditResult, ProjectStatus
from app.repositories.projects import ProjectRepository
from app.schemas.projects import (
    ProjectCreate,
    ProjectUpdate,
    ScanConfigResponse,
    ScanConfigUpdate,
    ScopeUpdate,
    ScopeValidationResponse,
)
from app.services.audit import AuditService
from app.services.scope_validation import ScopeValidationService


def url_fingerprint(url: str) -> str:
    """Compute canonical SHA-256 fingerprint of a project target URL."""
    return hashlib.sha256(url.strip().encode("utf-8")).hexdigest()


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

    async def get_project_or_404(self, db: AsyncSession, project_id: uuid.UUID) -> Project:
        project = await ProjectRepository.get_by_id(db, project_id)
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        return project

    async def create_project(
        self,
        db: AsyncSession,
        *,
        payload: ProjectCreate,
        actor: User,
        client_ip: str,
    ) -> Project:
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
        project = await self.get_project_or_404(db, project_id)
        updates = payload.model_dump(exclude_unset=True)
        url_changed = False
        if "name" in updates and updates["name"] is not None:
            project.name = str(updates["name"]).strip()
        if "url" in updates and updates["url"] is not None:
            new_url = str(updates["url"])
            if new_url != project.url:
                project.url = new_url
                url_changed = True
        if "environment" in updates and updates["environment"] is not None:
            project.environment = str(updates["environment"]).strip()
        if "description" in updates:
            project.description = updates["description"]
        if "owner_id" in updates:
            project.owner_id = updates["owner_id"]
        if "status" in updates and updates["status"] is not None:
            project.status = updates["status"]

        if url_changed:
            scope = await ProjectRepository.get_scope(db, project.id)
            if scope is not None:
                scope.approved = False
                scope.approved_by = None
                scope.approved_at = None
                scope.approved_url_fingerprint = None
                scope.revision += 1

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
        project = await self.get_project_or_404(db, project_id)
        project.status = ProjectStatus.ARCHIVED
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
        project = await self.get_project_or_404(db, project_id)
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
        await db.commit()
        await db.refresh(scope)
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
    ) -> AuthorizedScope:
        project = await self.get_project_or_404(db, project_id)
        scope = await ProjectRepository.get_scope(db, project_id)
        if scope is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Authorized scope not configured for project",
            )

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
        await db.commit()
        await db.refresh(scope)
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
    ) -> ScanConfigResponse:
        await self.get_project_or_404(db, project_id)
        cfg = await ProjectRepository.upsert_scan_config(
            db,
            project_id=project_id,
            depth=payload.depth,
            profile=payload.profile,
            modules=payload.modules,
            concurrency=payload.concurrency,
            duration_seconds=payload.durationSeconds,
            rate_limit=payload.rateLimit,
        )
        await AuditService.record(
            db,
            actor_id=actor.id,
            actor_email=actor.email,
            action="scan_config.updated",
            target=str(project_id),
            ip=client_ip,
            result=AuditResult.SUCCESS,
            details={"depth": payload.depth.value, "profile": payload.profile.value},
        )
        await db.commit()
        await db.refresh(cfg)
        return _to_scan_config_response(cfg)
