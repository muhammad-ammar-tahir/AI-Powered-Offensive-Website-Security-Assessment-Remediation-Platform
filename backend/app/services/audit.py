import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog
from app.models.enums import AuditResult
from app.repositories.audit import AuditRepository
from app.schemas.audit import AuditChainVerification, redact_audit_details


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
        await db.flush()
        prev_hash, tail_time = await AuditRepository.get_latest_hash_chain(db)
        now = datetime.now(UTC)
        if tail_time is not None and now <= tail_time:
            # Keep the existing cursor order even on clock regression or ties.
            now = tail_time.astimezone(UTC) + timedelta(microseconds=1)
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
    async def event(
        db: AsyncSession, actor: uuid.UUID | None, action: str, target: uuid.UUID,
        project: uuid.UUID | None = None, *, failed: bool = False,
    ) -> None:
        """Local operations retain opaque IDs only. The caller owns the commit."""
        await AuditService.record(
            db, actor_id=actor, actor_email="withheld" if actor else "maintenance",
            action=action, target=str(target), ip="withheld",
            result=AuditResult.FAILURE if failed else AuditResult.SUCCESS,
            details={"project_id": str(project)} if project else None,
        )

    @staticmethod
    async def verify_chain(db: AsyncSession) -> AuditChainVerification:
        """Check one ordered statement snapshot, stopping at the first broken link."""
        # Read stored columns, bypassing both ORM identity state and the current
        # response redactor. Historical payloads were hashed as originally saved.
        stmt = select(
            AuditLog.hash_chain, AuditLog.timestamp, AuditLog.actor_id, AuditLog.actor_email,
            AuditLog.action, AuditLog.target, AuditLog.ip, AuditLog.result, AuditLog.details,
        ).order_by(AuditLog.timestamp, AuditLog.id).execution_options(
            autoflush=False, yield_per=256,
        )
        previous = "GENESIS"
        checked = 0
        rows = await db.stream(stmt)
        try:
            async for row in rows:
                checked += 1
                expected = compute_audit_hash(
                    prev_hash=previous, timestamp=row.timestamp.astimezone(UTC),
                    actor_id=row.actor_id, actor_email=row.actor_email, action=row.action,
                    target=row.target, ip=row.ip, result=row.result, details=row.details,
                )
                if row.hash_chain != expected:
                    return AuditChainVerification(
                        status="discontinuity", checked=checked, first_discontinuity=checked,
                    )
                previous = row.hash_chain
        finally:
            await rows.close()
        return AuditChainVerification(status="valid", checked=checked)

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

