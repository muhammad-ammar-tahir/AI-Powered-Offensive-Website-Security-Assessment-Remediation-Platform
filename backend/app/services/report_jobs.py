"""A request key pins one project snapshot. Attempt tokens fence late deliveries."""

import asyncio
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import undefer

from app.core.config import get_settings
from app.models import ImportBatch, Project, Report, User
from app.models.enums import ReportType
from app.security.project_access import visible_project_ids
from app.services.audit import AuditService
from app.services.import_batch import _findings
from app.services.report_exports import MAX_BYTES, MEDIA, codec, generate
from app.services.report_snapshot import snapshot
from app.workers.celery_app import celery_app

LIMIT = 512
LEASE = timedelta(minutes=3)


async def enqueue(
    db: AsyncSession, project: Project, user: User, key: UUID, view: ReportType
) -> Report:
    # Serialize duplicate creates only within this project. Never publish before commit.
    await db.scalar(select(Project.id).where(Project.id == project.id).with_for_update())
    now = datetime.now(UTC)
    row = await db.scalar(
        select(Report)
        .where(Report.project_id == project.id, Report.request_key == key)
        .with_for_update()
    )
    if row:
        if not row.expires_at or row.expires_at <= now:
            raise HTTPException(410, "Export expired")
        if row.type != view:
            raise HTTPException(409, "Request key already used for another report type")
        if row.status == "ready" or (row.status != "failed" and row.updated_at > now - LEASE):
            return row
    else:
        batches = list(
            await db.scalars(
                select(ImportBatch).where(ImportBatch.project_id == project.id).limit(LIMIT + 1)
            )
        )
        pairs = list((await db.execute(_findings(project.id).limit(LIMIT + 1))).tuples())
        if len(batches) > LIMIT or len(pairs) > LIMIT:
            raise HTTPException(413, "Report input exceeds limit")
        row = Report(
            project_id=project.id,
            type=view,
            created_at=now,
            request_key=key,
            title="Imported finding review",
            date_range="All imports",
            expires_at=now + timedelta(hours=24),
        )
        row.frozen = codec.dump_json(snapshot(row, batches, pairs))
        if len(row.frozen) > MAX_BYTES:
            raise HTTPException(413, "Report input exceeds limit")
        db.add(row)
    token = uuid4()
    row.attempt = token
    row.created_by = user.id
    row.updated_at = now
    row.status = "queued"
    row.progress = 0
    await db.flush()
    await AuditService.event(db, user.id, "report.requested", row.id, project.id)
    await db.commit()
    try:
        await asyncio.to_thread(
            export_task.apply_async, args=[str(row.id), str(token)], expires=120, retry=False
        )
    except Exception:
        await fail(db, row.id, token, "queued")
        await db.refresh(row)
    return row


async def fail(db: AsyncSession, rid: UUID, token: UUID, expected: str) -> None:
    project = await db.scalar(
        update(Report)
        .where(Report.id == rid, Report.attempt == token, Report.status == expected)
        .values(status="failed", progress=0)
        .returning(Report.project_id)
    )
    if project:
        await AuditService.event(db, None, "report.failed", rid, project, failed=True)
    await db.commit()


async def process(factory: async_sessionmaker[AsyncSession], rid: UUID, token: UUID) -> None:
    async with factory() as db:
        row = await db.scalar(
            select(Report)
            .options(undefer(Report.frozen))
            .where(
                Report.id == rid,
                Report.attempt == token,
                Report.status == "queued",
                Report.expires_at > datetime.now(UTC),
            )
            .with_for_update()
        )
        if not row:
            return
        if (
            not row.created_by
            or not row.frozen
            or not await db.scalar(
                visible_project_ids(row.created_by).where(Project.id == row.project_id)
            )
        ):
            await fail(db, rid, token, "queued")
            return
        data = row.frozen
        row.status = "generating"
        row.progress = 10
        await db.commit()
        try:
            files = {k: b64encode(v).decode("ascii") for k, v in generate(data).items()}
            project = await db.scalar(
                update(Report)
                .where(
                    Report.id == rid,
                    Report.attempt == token,
                    Report.status == "generating",
                    Report.expires_at > datetime.now(UTC),
                )
                .values(
                    artifacts=files, status="ready", progress=100, formats=list(MEDIA), frozen=None
                )
                .returning(Report.project_id)
            )
            if project:
                await AuditService.event(db, None, "report.ready", rid, project)
            await db.commit()
        except Exception:
            await db.rollback()
            await fail(db, rid, token, "generating")


async def purge(db: AsyncSession) -> None:
    expired = (
        select(Report.id)
        .where(Report.expires_at <= datetime.now(UTC))
        .order_by(Report.expires_at)
        .limit(50)
        .with_for_update(skip_locked=True)
    )
    removed = await db.execute(
        delete(Report).where(Report.id.in_(expired)).execution_options(synchronize_session=False)
        .returning(Report.id, Report.project_id)
    )
    for rid, project in removed:
        await AuditService.event(db, None, "maintenance.report_expired", rid, project)
    await db.commit()


async def _run(rid: UUID | None = None, token: UUID | None = None) -> None:
    engine = create_async_engine(get_settings().DATABASE_URL)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        if rid and token:
            await process(factory, rid, token)
        else:
            async with factory() as db:
                await purge(db)
    finally:
        await engine.dispose()


@celery_app.task(ignore_result=True, soft_time_limit=45, time_limit=60)  # type: ignore[untyped-decorator]
def export_task(report_id: str, attempt: str) -> None:
    asyncio.run(_run(UUID(report_id), UUID(attempt)))


@celery_app.task(ignore_result=True, time_limit=30)  # type: ignore[untyped-decorator]
def expire_reports() -> None:
    asyncio.run(_run())
