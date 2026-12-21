import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthorizedScope, Project, ProjectMember, ScanProfile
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
        accessible_user_id: uuid.UUID | None = None,
    ) -> tuple[list[Project], int]:
        stmt = select(Project)
        count_stmt = select(func.count()).select_from(Project)

        if accessible_user_id is not None:
            member_subq = select(ProjectMember.project_id).where(
                ProjectMember.user_id == accessible_user_id
            )
            access_cond = or_(
                Project.owner_id == accessible_user_id,
                Project.id.in_(member_subq),
            )
            stmt = stmt.where(access_cond)
            count_stmt = count_stmt.where(access_cond)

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
            stmt.order_by(Project.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        items = list((await db.execute(stmt)).scalars().all())
        total = int((await db.execute(count_stmt)).scalar_one())
        return items, total

    @staticmethod
    async def get_by_id(
        db: AsyncSession, project_id: uuid.UUID, *, for_update: bool = False
    ) -> Project | None:
        stmt = select(Project).where(Project.id == project_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return (await db.execute(stmt)).scalar_one_or_none()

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
    async def get_scope(
        db: AsyncSession, project_id: uuid.UUID, *, for_update: bool = False
    ) -> AuthorizedScope | None:
        stmt = select(AuthorizedScope).where(AuthorizedScope.project_id == project_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return (await db.execute(stmt)).scalar_one_or_none()

    @staticmethod
    def invalidate_approval(scope: AuthorizedScope) -> None:
        scope.approved = False
        scope.approved_by = None
        scope.approved_at = None
        scope.approved_url_fingerprint = None
        scope.revision += 1

    @staticmethod
    async def upsert_scope(
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        domains: list[str],
        cidrs: list[str],
        ports: list[int],
        paths: list[str],
        allow_private: bool = False,
    ) -> AuthorizedScope:
        scope = await ProjectRepository.get_scope(db, project_id, for_update=True)
        if scope is None:
            scope = AuthorizedScope(
                project_id=project_id,
                domains=domains,
                cidrs=cidrs,
                ports=ports,
                paths=paths,
                allow_private=allow_private,
                revision=1,
                approved=False,
                approved_url_fingerprint=None,
            )
            db.add(scope)
        else:
            scope.domains = domains
            scope.cidrs = cidrs
            scope.ports = ports
            scope.paths = paths
            scope.allow_private = allow_private
            ProjectRepository.invalidate_approval(scope)
        await db.flush()
        return scope

    @staticmethod
    async def approve_scope(
        db: AsyncSession,
        *,
        scope: AuthorizedScope,
        approved_by: uuid.UUID,
        approved_at: datetime,
        allow_private: bool,
        approved_url_fingerprint: str,
    ) -> AuthorizedScope:
        scope.approved = True
        scope.approved_by = approved_by
        scope.approved_at = approved_at
        scope.allow_private = allow_private
        scope.approved_url_fingerprint = approved_url_fingerprint
        scope.revision += 1
        await db.flush()
        return scope

    @staticmethod
    async def get_scan_config(db: AsyncSession, project_id: uuid.UUID) -> ScanProfile | None:
        return (
            await db.execute(
                select(ScanProfile)
                .where(ScanProfile.project_id == project_id)
                .order_by(ScanProfile.updated_at.desc(), ScanProfile.id.desc())
                .execution_options(populate_existing=True)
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
        expected_updated_at: datetime | None,
    ) -> ScanProfile | None:
        config = await ProjectRepository.get_scan_config(db, project_id)
        if (config.updated_at if config else None) != expected_updated_at:
            return None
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
            config.updated_at = max(
                datetime.now(UTC), config.updated_at + timedelta(microseconds=1)
            )
            config.depth = depth
            config.name = profile
            config.modules = modules
            config.concurrency = concurrency
            config.duration_seconds = duration_seconds
            config.rate_limit = rate_limit
        await db.flush()
        return config
