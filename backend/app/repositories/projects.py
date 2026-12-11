import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthorizedScope, Project, ScanProfile
from app.models.enums import ProjectStatus, ScanDepth, ScanProfileName


class ProjectRepository:
    """Data access layer for projects, authorized scopes, and scan configs."""

    @staticmethod
    async def list_paginated(
        db: AsyncSession,
        *,
        page: int,
        page_size: int,
        environment: str | None = None,
        status: ProjectStatus | None = None,
        search: str | None = None,
    ) -> tuple[list[Project], int]:
        stmt = select(Project)
        count_stmt = select(func.count()).select_from(Project)

        if environment:
            stmt = stmt.where(Project.environment == environment)
            count_stmt = count_stmt.where(Project.environment == environment)
        if status is not None:
            stmt = stmt.where(Project.status == status)
            count_stmt = count_stmt.where(Project.status == status)
        if search:
            pattern = f"%{search.strip()}%"
            cond = or_(Project.name.ilike(pattern), Project.url.ilike(pattern))
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)

        stmt = (
            stmt.order_by(Project.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await db.execute(stmt)).scalars().all())
        total = int((await db.execute(count_stmt)).scalar_one())
        return items, total

    @staticmethod
    async def get_by_id(db: AsyncSession, project_id: uuid.UUID) -> Project | None:
        result = await db.execute(select(Project).where(Project.id == project_id))
        return result.scalar_one_or_none()

    @staticmethod
    async def create(
        db: AsyncSession,
        *,
        name: str,
        url: str,
        environment: str,
        description: str | None,
        owner_id: uuid.UUID | None,
    ) -> Project:
        project = Project(
            name=name,
            url=url,
            environment=environment,
            description=description,
            owner_id=owner_id,
            status=ProjectStatus.ACTIVE,
        )
        db.add(project)
        await db.flush()
        return project

    @staticmethod
    async def get_scope(db: AsyncSession, project_id: uuid.UUID) -> AuthorizedScope | None:
        return (
            await db.execute(
                select(AuthorizedScope).where(AuthorizedScope.project_id == project_id)
            )
        ).scalar_one_or_none()

    @staticmethod
    async def upsert_scope(
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        domains: list[str],
        cidrs: list[str],
        ports: list[int],
        paths: list[str],
    ) -> AuthorizedScope:
        scope = await ProjectRepository.get_scope(db, project_id)
        if scope is None:
            scope = AuthorizedScope(
                project_id=project_id,
                domains=domains,
                cidrs=cidrs,
                ports=ports,
                paths=paths,
                approved=False,
            )
            db.add(scope)
        else:
            scope.domains = domains
            scope.cidrs = cidrs
            scope.ports = ports
            scope.paths = paths
            scope.approved = False
            scope.approved_by = None
            scope.approved_at = None
        await db.flush()
        return scope

    @staticmethod
    async def approve_scope(
        db: AsyncSession,
        *,
        scope: AuthorizedScope,
        approved_by: uuid.UUID,
        approved_at: datetime,
    ) -> AuthorizedScope:
        scope.approved = True
        scope.approved_by = approved_by
        scope.approved_at = approved_at
        await db.flush()
        return scope

    @staticmethod
    async def get_scan_config(db: AsyncSession, project_id: uuid.UUID) -> ScanProfile | None:
        return (
            await db.execute(
                select(ScanProfile)
                .where(ScanProfile.project_id == project_id)
                .order_by(ScanProfile.updated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    @staticmethod
    async def upsert_scan_config(
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        depth: ScanDepth,
        profile: ScanProfileName,
        modules: list[str],
        concurrency: int,
        duration_seconds: int,
        rate_limit: int,
    ) -> ScanProfile:
        config = await ProjectRepository.get_scan_config(db, project_id)
        if config is None:
            config = ScanProfile(
                project_id=project_id,
                depth=depth,
                name=profile,
                modules=modules,
                concurrency=concurrency,
                duration_seconds=duration_seconds,
                rate_limit=rate_limit,
            )
            db.add(config)
        else:
            config.depth = depth
            config.name = profile
            config.modules = modules
            config.concurrency = concurrency
            config.duration_seconds = duration_seconds
            config.rate_limit = rate_limit
        await db.flush()
        return config
