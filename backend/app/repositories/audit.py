import base64
import uuid
from datetime import datetime

from sqlalchemy import and_, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog
from app.models.enums import AuditResult


def encode_audit_cursor(ts: datetime, row_id: uuid.UUID) -> str:
    raw = f"{ts.isoformat()}|{row_id}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_audit_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        ts_str, id_str = raw.split("|", 1)
        return datetime.fromisoformat(ts_str), uuid.UUID(id_str)
    except Exception as exc:
        raise ValueError("Invalid audit log cursor") from exc


class AuditRepository:
    """Data access helpers for append-only audit logs."""

    @staticmethod
    async def get_latest_hash_chain(db: AsyncSession) -> str:
        stmt = (
            select(AuditLog.hash_chain)
            .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
            .limit(1)
        )
        latest = (await db.execute(stmt)).scalar_one_or_none()
        return latest if latest else "GENESIS"

    @staticmethod
    async def create(
        db: AsyncSession,
        *,
        actor_id: uuid.UUID | None,
        actor_email: str,
        action: str,
        target: str,
        ip: str,
        result: AuditResult,
        details: dict[str, object] | None = None,
        timestamp: datetime | None = None,
        hash_chain: str = "",
    ) -> AuditLog:
        entry = AuditLog(
            actor_id=actor_id,
            actor_email=actor_email,
            action=action,
            target=target,
            ip=ip,
            result=result,
            details=details,
            hash_chain=hash_chain,
        )
        if timestamp is not None:
            entry.timestamp = timestamp
        db.add(entry)
        return entry

    @staticmethod
    async def list_cursor_paginated(
        db: AsyncSession,
        *,
        limit: int,
        project_id: uuid.UUID | None = None,
        actor_id: uuid.UUID | None = None,
        action: str | None = None,
        from_ts: datetime | None = None,
        to_ts: datetime | None = None,
        cursor: str | None = None,
    ) -> tuple[list[AuditLog], str | None]:
        stmt = select(AuditLog)
        conditions = []

        if project_id is not None:
            pid_str = str(project_id)
            conditions.append(
                or_(
                    AuditLog.target == pid_str,
                    AuditLog.details["project_id"].astext == pid_str,
                )
            )
        if actor_id is not None:
            conditions.append(AuditLog.actor_id == actor_id)
        if action:
            conditions.append(AuditLog.action == action.strip())
        if from_ts is not None:
            conditions.append(AuditLog.timestamp >= from_ts)
        if to_ts is not None:
            conditions.append(AuditLog.timestamp <= to_ts)
        if cursor:
            cursor_ts, cursor_id = decode_audit_cursor(cursor)
            conditions.append(
                tuple_(AuditLog.timestamp, AuditLog.id) < (cursor_ts, cursor_id)
            )

        if conditions:
            stmt = stmt.where(and_(*conditions))

        stmt = stmt.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).limit(limit + 1)
        rows = list((await db.execute(stmt)).scalars().all())

        next_cursor: str | None = None
        if len(rows) > limit:
            rows = rows[:limit]
            last = rows[-1]
            next_cursor = encode_audit_cursor(last.timestamp, last.id)

        return rows, next_cursor
