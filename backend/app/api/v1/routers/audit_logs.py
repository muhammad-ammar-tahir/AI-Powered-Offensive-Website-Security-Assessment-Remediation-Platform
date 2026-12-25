import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_role
from app.db.session import get_db
from app.models import User
from app.models.enums import UserRole
from app.schemas.audit import AuditChainVerification, AuditLogResponse, PaginatedAuditLogsResponse
from app.services.audit import AuditService

router = APIRouter(
    prefix="/audit-logs",
    tags=["audit-logs"],
    dependencies=[Depends(require_role(UserRole.HEAD))],
)


@router.get("", response_model=PaginatedAuditLogsResponse)
async def list_audit_logs(
    _head_user: Annotated[User, Depends(require_role(UserRole.HEAD))],
    db: Annotated[AsyncSession, Depends(get_db)],
    project_id: Annotated[uuid.UUID | None, Query()] = None,
    actor_id: Annotated[uuid.UUID | None, Query()] = None,
    action: str | None = Query(default=None),
    from_ts: Annotated[datetime | None, Query(alias="from")] = None,
    to_ts: Annotated[datetime | None, Query(alias="to")] = None,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> PaginatedAuditLogsResponse:
    """Return cursor-paginated, read-only audit logs (Head role only)."""
    items, next_cursor = await AuditService.list_logs(
        db,
        limit=limit,
        project_id=project_id,
        actor_id=actor_id,
        action=action,
        from_ts=from_ts,
        to_ts=to_ts,
        cursor=cursor,
    )
    return PaginatedAuditLogsResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        next_cursor=next_cursor,
    )


@router.get("/verify")
async def verify_audit_chain(
    response: Response, db: Annotated[AsyncSession, Depends(get_db)],
) -> AuditChainVerification:
    """Verify the complete chain without returning event fields or hashes."""
    response.headers["Cache-Control"] = "no-store"
    summary = await AuditService.verify_chain(db)
    if summary.status == "discontinuity":
        response.headers["X-Audit-Action"] = (
            "Preserve database and backups. Compare with last trusted snapshot. Do not rehash."
        )
    return summary
