import uuid
from datetime import datetime

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project, ProjectMember, ScanEvent, ScanJob, User
from app.models.enums import (
    ScanDepth,
    ScanExecutionMode,
    ScanProfileName,
    ScanStatus,
    UserRole,
)


class ScanRepository:
    """Data access layer for scan_jobs and scan_events."""

    @staticmethod
    async def create_job(
        db: AsyncSession,
        *,
        project_id: uuid.UUID,
        profile_id: uuid.UUID | None,
        created_by: uuid.UUID,
        depth: ScanDepth,
        profile: ScanProfileName,
        execution_mode: ScanExecutionMode = ScanExecutionMode.SIMULATION,
        modules: list[str] | None = None,
        concurrency: int = 1,
        duration_seconds: int = 60,
        rate_limit: int = 1,
        acknowledge_risk: bool = False,
        dispatch_attempts: int = 0,
        scope_snapshot: dict[str, object] | None = None,
        config_snapshot: dict[str, object] | None = None,
    ) -> ScanJob:
        job = ScanJob(
            project_id=project_id,
            profile_id=profile_id,
            created_by=created_by,
            depth=depth,
            profile=profile,
            execution_mode=execution_mode,
            status=ScanStatus.QUEUED,
            stage="queued",
            progress=0,
            modules=list(modules or []),
            concurrency=concurrency,
            duration_seconds=duration_seconds,
            rate_limit=rate_limit,
            acknowledge_risk=acknowledge_risk,
            dispatch_attempts=dispatch_attempts,
            scope_snapshot=scope_snapshot,
            config_snapshot=config_snapshot,
        )
        db.add(job)
        await db.flush()
        return job

    @staticmethod
    async def get_job_by_id(db: AsyncSession, job_id: uuid.UUID) -> ScanJob | None:
        result = await db.execute(select(ScanJob).where(ScanJob.id == job_id))
        return result.scalar_one_or_none()

    @staticmethod
    async def list_by_project(
        db: AsyncSession,
        project_id: uuid.UUID,
    ) -> list[ScanJob]:
        stmt = (
            select(ScanJob)
            .where(ScanJob.project_id == project_id)
            .order_by(ScanJob.created_at.desc())
        )
        return list((await db.execute(stmt)).scalars().all())

    @staticmethod
    async def list_for_user(db: AsyncSession, actor: User) -> list[ScanJob]:
        if actor.role == UserRole.HEAD:
            stmt = select(ScanJob).order_by(ScanJob.created_at.desc())
            return list((await db.execute(stmt)).scalars().all())
        stmt = (
            select(ScanJob)
            .join(Project, Project.id == ScanJob.project_id)
            .outerjoin(ProjectMember, ProjectMember.project_id == Project.id)
            .where(
                or_(
                    Project.owner_id == actor.id,
                    ProjectMember.user_id == actor.id,
                )
            )
            .distinct()
            .order_by(ScanJob.created_at.desc())
        )
        return list((await db.execute(stmt)).scalars().all())

    @staticmethod
    async def list_events_paginated(
        db: AsyncSession,
        job_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        cursor: str | None = None,
    ) -> tuple[list[ScanEvent], int, str | None]:
        count_stmt = (
            select(func.count()).select_from(ScanEvent).where(ScanEvent.job_id == job_id)
        )
        total = int((await db.execute(count_stmt)).scalar_one())

        base_stmt = select(ScanEvent).where(ScanEvent.job_id == job_id)
        if cursor:
            if "|" in cursor:
                ts_raw, eid_raw = cursor.split("|", 1)
                cursor_ts = datetime.fromisoformat(ts_raw)
                cursor_eid = uuid.UUID(eid_raw)
                base_stmt = base_stmt.where(
                    tuple_(ScanEvent.timestamp, ScanEvent.event_id) > (cursor_ts, cursor_eid)
                )
            else:
                cursor_ts = datetime.fromisoformat(cursor)
                base_stmt = base_stmt.where(ScanEvent.timestamp > cursor_ts)
            stmt = (
                base_stmt.order_by(ScanEvent.timestamp.asc(), ScanEvent.event_id.asc())
                .limit(page_size + 1)
            )
            rows = list((await db.execute(stmt)).scalars().all())
            has_more = len(rows) > page_size
            events = rows[:page_size]
        else:
            stmt = (
                base_stmt.order_by(ScanEvent.timestamp.asc(), ScanEvent.event_id.asc())
                .offset((page - 1) * page_size)
                .limit(page_size + 1)
            )
            rows = list((await db.execute(stmt)).scalars().all())
            has_more = len(rows) > page_size
            events = rows[:page_size]

        next_cursor = (
            f"{events[-1].timestamp.isoformat()}|{events[-1].event_id}"
            if has_more and events
            else None
        )
        return events, total, next_cursor

