import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin
from app.models.enums import Confidence, FindingStatus, Severity


class Finding(UUIDTimestampMixin, Base):
    """Normalized security finding discovered by a scanner."""

    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("project_id", "id", name="uq_findings_project_id_id"),
        Index("ix_findings_project_status_severity", "project_id", "status", "severity"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    scan_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("scan_jobs.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    severity: Mapped[Severity] = mapped_column(
        SAEnum(
            Severity,
            name="severity",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
    )
    status: Mapped[FindingStatus] = mapped_column(
        SAEnum(
            FindingStatus,
            name="finding_status",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
        default=FindingStatus.OPEN,
    )
    status_revision: Mapped[int] = mapped_column(server_default="0")
    risk_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confidence: Mapped[Confidence] = mapped_column(
        SAEnum(
            Confidence,
            name="confidence",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
        default=Confidence.POTENTIAL,
    )
    component: Mapped[str] = mapped_column(String(500), nullable=False)
    scanner: Mapped[str] = mapped_column(String(80), nullable=False)
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    regressed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class FindingTransition(Base):
    """Append-only imported finding decisions. Revision zero is the initial open state."""

    __tablename__ = "finding_transitions"
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "finding_id"], ["findings.project_id", "findings.id"]),
        ForeignKeyConstraint(
            ["project_id", "batch_id"], ["import_batches.project_id", "import_batches.id"]
        ),
        CheckConstraint("revision > 0 AND from_status <> to_status", name="ck_finding_transition"),
        CheckConstraint(
            "(to_status = 'accepted_risk') = (expires_at IS NOT NULL)", name="ck_risk_deadline"
        ),
        CheckConstraint("reviewed OR to_status = 'open'", name="ck_review_required"),
    )
    finding_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID]
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    audit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("audit_logs.id"), unique=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    from_status: Mapped[FindingStatus] = mapped_column(Finding.status.type)
    to_status: Mapped[FindingStatus] = mapped_column(Finding.status.type)
    confidence: Mapped[Confidence] = mapped_column(Finding.confidence.type)
    rationale: Mapped[str] = mapped_column(String(64))
    affected_version: Mapped[str | None] = mapped_column(String(128))
    reviewed: Mapped[bool]
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
