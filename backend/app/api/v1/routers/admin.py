import asyncio
import shutil
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_role
from app.db.session import get_db
from app.models.enums import UserRole

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_role(UserRole.HEAD))],
)


@router.get("/status")
async def admin_status() -> dict[str, str]:
    """Head-only administrative status endpoint."""
    return {"status": "ok", "scope": "admin"}


READINESS = text("""
    SELECT coalesce(max(greatest(0, floor(extract(epoch FROM now()-updated_at))))
              FILTER (WHERE status='queued'), 0)::bigint AS queue_lag_seconds,
           count(*) FILTER (WHERE status='failed') AS failed_reports,
           (SELECT count(*) FROM scan_cleanup_tasks
              WHERE status='pending') AS cleanup_backlog,
           pg_database_size(current_database()) AS database_bytes
    FROM reports WHERE request_key IS NOT NULL AND expires_at > now()
""")


@router.get("/readiness")
async def readiness_metrics(
    response: Response, db: Annotated[AsyncSession, Depends(get_db)]
) -> dict[str, object]:
    """Head-only operational indicators. Keep the existing /ready probe stable."""
    response.headers["Cache-Control"] = "no-store"
    try:
        async with asyncio.timeout(2):
            result = await db.execute(READINESS)
            row = result.mappings().one()
            disk = await asyncio.to_thread(shutil.disk_usage, "/tmp")
            pressure = disk.free < 64 * 1024**2 or disk.free < disk.total // 10
            degraded = (
                pressure or row.queue_lag_seconds > 120 or row.cleanup_backlog or row.failed_reports
            )
            return dict(
                row,
                status="degraded" if degraded else "ready",
                temporary_free_bytes=disk.free,
                storage_pressure=pressure,
            )
    except Exception:
        response.status_code = 503
        return {"status": "unavailable"}
