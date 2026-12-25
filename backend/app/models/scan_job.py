import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    event,
    func,
    inspect,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin
from app.models.enums import ScanDepth, ScanExecutionMode, ScanProfileName, ScanStatus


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
    execution_mode: Mapped[ScanExecutionMode] = mapped_column(
        SAEnum(
            ScanExecutionMode,
            name="scan_execution_mode",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
        default=ScanExecutionMode.SIMULATION,
        server_default="simulation",
    )
    stage: Mapped[str] = mapped_column(String(120), nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    modules: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    concurrency: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    duration_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60, server_default="60"
    )
    rate_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    acknowledge_risk: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    dispatch_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_dispatch_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    container_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    scope_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    config_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    result_summary: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)


    @property
    def is_local_fixture(self) -> bool:
        """Legacy jobs may still own resources, even with no saved container ID."""
        if self.container_id is not None:
            return False
        return any(
            (source or {}).get("execution_path") in {"local_fixture", "fake_supervisor"}
            for source in (self.config_snapshot, self.result_summary)
        ) and self.execution_mode in {
            ScanExecutionMode.SIMULATION, ScanExecutionMode.ORCHESTRATION_TEST,
        }


@event.listens_for(ScanJob, "before_update")
def _guard_job_edits(_mapper: object, _connection: object, job: ScanJob) -> None:
    """Lifecycle changes must use the conditional state and heartbeat writes."""
    changes = {attr.key for attr in inspect(job).attrs if attr.history.has_changes()}
    if "execution_mode" in changes:
        raise ValueError("execution_mode is immutable")
    if changes:
        raise ValueError("Use guarded job updates")


class ScanCleanupTask(Base):
    """Durable cleanup obligation independent of scan deletion."""

    __tablename__ = "scan_cleanup_tasks"

    __table_args__ = (
        CheckConstraint(
            "status IN ('awaiting_terminal', 'pending', 'completed')",
            name="ck_scan_cleanup_tasks_status",
        ),
        CheckConstraint(
            "attempts >= 0",
            name="ck_scan_cleanup_tasks_attempts",
        ),
        Index(
            "ix_scan_cleanup_tasks_status_next_attempt",
            "status",
            "next_attempt_at",
        ),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
    )

    container_id: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="awaiting_terminal",
        server_default="awaiting_terminal",
    )

    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

