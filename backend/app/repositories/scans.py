import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ScanEvent, ScanJob
from app.models.enums import ScanDepth, ScanProfileName, ScanStatus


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
    ) -> ScanJob:
        job = ScanJob(
            project_id=project_id,
            profile_id=profile_id,
            created_by=created_by,
            depth=depth,
            profile=profile,
            status=ScanStatus.QUEUED,
            stage="queued",
            progress=0,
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
    async def list_events_paginated(
        db: AsyncSession,
        job_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
    ) -> tuple[list[ScanEvent], int]:
        stmt = (
            select(ScanEvent)
            .where(ScanEvent.job_id == job_id)
            .order_by(ScanEvent.timestamp.asc(), ScanEvent.created_at.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        count_stmt = (
            select(func.count()).select_from(ScanEvent).where(ScanEvent.job_id == job_id)
        )
        events = list((await db.execute(stmt)).scalars().all())
        total = int((await db.execute(count_stmt)).scalar_one())
        return events, total

