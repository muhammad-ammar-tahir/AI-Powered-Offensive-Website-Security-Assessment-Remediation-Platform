import uuid
from datetime import date

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin


class RemediationTask(UUIDTimestampMixin, Base):
    """Developer remediation assignment linked to a finding."""

    __tablename__ = "remediation_tasks"

    finding_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("findings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="assigned")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Revision zero preserves legacy assignments without inventing an owner or review.
    revision: Mapped[int] = mapped_column(server_default="0")
    progress: Mapped[int] = mapped_column(server_default="0")
    due_date: Mapped[date | None]
    membership_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_members.id", ondelete="SET NULL")
    )
    __table_args__ = (
        Index(
            "uq_current_remediation",
            "finding_id",
            unique=True,
            postgresql_where=text("revision > 0"),
        ),
        CheckConstraint(
            "revision >= 0 AND progress BETWEEN 0 AND 100", name="ck_remediation_progress"
        ),
    )
