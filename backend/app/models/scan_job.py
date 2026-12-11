import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin
from app.models.enums import ScanDepth, ScanProfileName, ScanStatus


class ScanJob(UUIDTimestampMixin, Base):
    """Execution record for a security assessment scan."""

    __tablename__ = "scan_jobs"
    __table_args__ = (Index("ix_scan_jobs_project_id_status", "project_id", "status"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("scan_profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    depth: Mapped[ScanDepth] = mapped_column(
        SAEnum(
            ScanDepth,
            name="scan_depth",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
        default=ScanDepth.BLACKBOX,
    )
    profile: Mapped[ScanProfileName] = mapped_column(
        SAEnum(
            ScanProfileName,
            name="scan_profile_name",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
        default=ScanProfileName.PASSIVE,
    )
    status: Mapped[ScanStatus] = mapped_column(
        SAEnum(
            ScanStatus,
            name="scan_status",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
        default=ScanStatus.QUEUED,
    )
    stage: Mapped[str] = mapped_column(String(120), nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

