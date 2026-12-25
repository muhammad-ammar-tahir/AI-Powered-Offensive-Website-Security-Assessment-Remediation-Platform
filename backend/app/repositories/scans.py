import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ScanEvent, ScanJob, User
from app.models.enums import (
    ScanDepth,
    ScanExecutionMode,
    ScanProfileName,
    ScanStatus,
)
from app.models.scan_job import ScanCleanupTask
from app.security.project_access import visible_project_ids
from app.services.job_lifecycle_lock import acquire_job_lifecycle_lock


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
        execution_mode: ScanExecutionMode,
        modules: list[str] | None = None,
        concurrency: int = 1,
        duration_seconds: int = 60,
        rate_limit: int = 1,
        acknowledge_risk: bool = False,
        dispatch_attempts: int = 0,
        scope_snapshot: dict[str, object] | None = None,
        config_snapshot: dict[str, object] | None = None,
    ) -> ScanJob:
        if not isinstance(execution_mode, ScanExecutionMode):
            raise ValueError("An explicit execution_mode is required")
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
    async def record_heartbeat(
        db: AsyncSession, job_id: uuid.UUID, worker_id: str, *, container_id: str | None = None
    ) -> bool:
        """Accept liveness and container metadata only from the current running owner."""
        if not worker_id or not worker_id.strip():
            return False
        await acquire_job_lifecycle_lock(db, str(job_id), wait=True)
        now = func.greatest(
            datetime.now(UTC), ScanJob.updated_at, ScanJob.started_at, ScanJob.last_heartbeat_at
        )
        stmt = update(ScanJob).where(
            ScanJob.id == job_id, ScanJob.worker_id == worker_id,
            ScanJob.status == ScanStatus.RUNNING, ScanJob.finished_at.is_(None),
        ).values(last_heartbeat_at=now, updated_at=now)
        if container_id is not None:
            stmt = stmt.where(
                or_(ScanJob.container_id.is_(None), ScanJob.container_id == container_id)
            ).values(container_id=container_id)
        return await db.scalar(stmt.returning(ScanJob.id)) is not None

    @staticmethod
    async def record_fixture_handoff(
        db: AsyncSession, job_id: uuid.UUID, worker_id: str, fixture_id: str, *, released: bool,
    ) -> None:
        """Record a late receipt or verified release without editing the terminal job."""
        if fixture_id != f"fixture-{job_id}":
            raise ValueError("Invalid fixture identity")
        await acquire_job_lifecycle_lock(db, str(job_id), wait=True)
        owner = select(ScanJob.id).where(
            ScanJob.id == job_id, ScanJob.worker_id == worker_id,
            ScanJob.execution_mode == ScanExecutionMode.ORCHESTRATION_TEST,
            ScanJob.container_id.is_(None),
        ).exists()
        now = datetime.now(UTC)
        stmt = update(ScanCleanupTask).where(
            ScanCleanupTask.job_id == job_id, owner,
            ScanCleanupTask.status.in_(("awaiting_terminal", "pending")),
        ).values(updated_at=now)
        if released:
            stmt = stmt.where(ScanCleanupTask.container_id == fixture_id).values(
                status="completed", completed_at=now, last_error=None, next_attempt_at=None,
            )
        else:
            stmt = stmt.where(ScanCleanupTask.container_id.is_(None)).values(
                container_id=fixture_id, next_attempt_at=now,
            )
        if await db.scalar(stmt.returning(ScanCleanupTask.job_id)) is None:
            raise ValueError("Unverified fixture ownership")

    @staticmethod
    async def get_job_by_id(
        db: AsyncSession, job_id: uuid.UUID, *, for_update: bool = False
    ) -> ScanJob | None:
        stmt = select(ScanJob).where(ScanJob.id == job_id)
        if for_update:
            await acquire_job_lifecycle_lock(db, str(job_id), wait=True)
            stmt = stmt.execution_options(populate_existing=True)
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def active_jobs(db: AsyncSession, project_id: uuid.UUID) -> list[ScanJob]:
        # Caller holds the project lock until the queued record commits.
        stmt = select(ScanJob).where(
            ScanJob.project_id == project_id,
            ScanJob.status.in_((ScanStatus.QUEUED, ScanStatus.RUNNING)),
        )
        return list(await db.scalars(stmt))

    @staticmethod
    async def cleanup_statuses(
        db: AsyncSession, ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[str, int]]:
        if not ids:
            return {}
        rows = await db.execute(
            select(ScanCleanupTask.job_id, ScanCleanupTask.status, ScanCleanupTask.attempts)
            .where(ScanCleanupTask.job_id.in_(ids))
        )
        return {key: (state, attempts) for key, state, attempts in rows}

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
        stmt = (
            select(ScanJob)
            .where(ScanJob.project_id.in_(visible_project_ids(actor.id)))
            .order_by(ScanJob.created_at.desc())
        )
        return list(await db.scalars(stmt))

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

