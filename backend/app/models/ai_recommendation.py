from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin


class AiRecommendation(UUIDTimestampMixin, Base):
    """Private advisory record, separate from the reviewed finding."""

    __tablename__ = "ai_recommendations"
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "finding_id"], ["findings.project_id", "findings.id"]),
        ForeignKeyConstraint(
            ["finding_id", "revision"],
            ["finding_transitions.finding_id", "finding_transitions.revision"],
        ),
        UniqueConstraint(
            "owner_id",
            "finding_id",
            "revision",
            "provider",
            "model",
            "input_digest",
            "prompt_version",
            name="uq_ai_recommendation_input",
        ),
        CheckConstraint(
            "(state='pending' AND rejected_at IS NULL AND approved_at IS NULL) OR "
            "(state='approved' AND approved_at IS NOT NULL AND rejected_at IS NULL) OR "
            "(state='rejected' AND rejected_at IS NOT NULL)",
            name="ck_ai_recommendation_state",
        ),
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    project_id: Mapped[UUID]
    finding_id: Mapped[UUID]
    revision: Mapped[int]
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(200))
    input_digest: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(32))
    state: Mapped[str] = mapped_column(String(16), default="pending")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    guidance: Mapped[dict[str, object]] = mapped_column(JSONB)
