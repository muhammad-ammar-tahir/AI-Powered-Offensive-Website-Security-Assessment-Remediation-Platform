import hashlib
import json
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog
from app.models.enums import AuditResult
from app.repositories.audit import AuditRepository
from app.schemas.audit import redact_audit_details


def compute_audit_hash(
    *,
    prev_hash: str,
    timestamp: datetime,
    actor_id: uuid.UUID | None,
    actor_email: str,
    action: str,
    target: str,
    ip: str,
    result: AuditResult,
    details: dict[str, object] | None,
) -> str:
    """Compute SHA-256 hash chain linking previous hash and canonical row content."""
    canonical = (
        f"{prev_hash}|{timestamp.isoformat()}|{actor_id or ''}|{actor_email}|"
        f"{action}|{target}|{ip}|{result.value}|{json.dumps(details or {}, sort_keys=True)}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditService:
    """Service layer for tamper-evident audit logging and querying."""

    @staticmethod
    async def record(
        db: AsyncSession,
        *,
        actor_id: uuid.UUID | None,
        actor_email: str,
        action: str,
        target: str,
        ip: str,
        result: AuditResult,
        details: dict[str, object] | None = None,
    ) -> AuditLog:
        details = redact_audit_details(details)
        prev_hash = await AuditRepository.get_latest_hash_chain(db)
        now = datetime.now(UTC)
        hash_chain = compute_audit_hash(
            prev_hash=prev_hash,
            timestamp=now,
            actor_id=actor_id,
            actor_email=actor_email,
            action=action,
            target=target,
            ip=ip,
            result=result,
            details=details,
        )
        return await AuditRepository.create(
            db,
            actor_id=actor_id,
            actor_email=actor_email,
            action=action,
            target=target,
            ip=ip,
            result=result,
            details=details,
            timestamp=now,
            hash_chain=hash_chain,
        )

    @staticmethod
    async def list_logs(
        db: AsyncSession,
        *,
        limit: int,
        project_id: uuid.UUID | None,
        actor_id: uuid.UUID | None,
        action: str | None,
        from_ts: datetime | None,
        to_ts: datetime | None,
        cursor: str | None,
    ) -> tuple[list[AuditLog], str | None]:
        try:
            return await AuditRepository.list_cursor_paginated(
                db,
                limit=limit,
                project_id=project_id,
                actor_id=actor_id,
                action=action,
                from_ts=from_ts,
                to_ts=to_ts,
                cursor=cursor,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

