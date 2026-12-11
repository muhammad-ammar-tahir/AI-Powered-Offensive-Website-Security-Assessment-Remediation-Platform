import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, desc, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin
from app.models.enums import AuditResult


class AuditLog(UUIDTimestampMixin, Base):
    """Append-only audit trail of platform actions."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_timestamp_desc", desc("timestamp")),)

    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_email: Mapped[str] = mapped_column(String(320), nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    target: Mapped[str] = mapped_column(String(300), nullable=False)
    ip: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[AuditResult] = mapped_column(
        SAEnum(
            AuditResult,
            name="audit_result",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
    )
    details: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    hash_chain: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        server_default="",
    )

