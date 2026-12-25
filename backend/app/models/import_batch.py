import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = (
        UniqueConstraint("project_id", "source_sha256", "parser_version", name="uq_import_replay"),
        UniqueConstraint("project_id", "id", name="uq_import_project_batch"),
        Index("ix_import_project_time", "project_id", "created_at", "id"),
        CheckConstraint("status IN ('parsed','partial')", name="ck_import_status"),
        CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="ck_import_digest"),
        CheckConstraint("synthetic AND redaction_version = 1", name="ck_import_redacted"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    source: Mapped[str] = mapped_column(String(40))
    source_sha256: Mapped[str] = mapped_column(String(64))
    parser_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(8))
    synthetic: Mapped[bool]
    redaction_version: Mapped[int]
    warnings: Mapped[list[str]] = mapped_column(JSONB)
    rejected_lines: Mapped[list[int]] = mapped_column(JSONB)


class ImportObservation(Base):
    """Immutable, project-bound evidence. Inventory and review notes need no finding."""

    __tablename__ = "import_observations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "batch_id"],
            ["import_batches.project_id", "import_batches.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["project_id", "finding_id"], ["findings.project_id", "findings.id"]),
        CheckConstraint("ordinal BETWEEN 0 AND 63", name="ck_import_ordinal"),
        CheckConstraint(
            "kind IN ('issue','inventory','review') AND "
            "(kind = 'issue') = (finding_id IS NOT NULL)",
            name="ck_import_kind",
        ),
        CheckConstraint(
            "jsonb_typeof(evidence) = 'object' AND evidence - ARRAY["
            "'rule','component','severity','source_index','source_indices','ports','review_required',"
            "'alert_id','plugin_id','confidence','routes','locators','location','source_line',"
            "'tool_version','tool','path','previous_path','start_line','end_line','source_revision',"
            "'ecosystem','name','version','aliases','severity_source','fixed_versions',"
            "'property','observed','expected','category','review_date','valid_until',"
            "'freshness','target_index','port','skipped'] = '{}'::jsonb",
            name="ck_import_evidence",
        ),
    )
    evidence_ref: Mapped[uuid.UUID] = mapped_column(
        unique=True, server_default=func.gen_random_uuid()
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now() + interval '30 days'")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    batch_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[uuid.UUID]
    finding_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)
    kind: Mapped[str] = mapped_column(String(12))
    evidence: Mapped[dict[str, object]] = mapped_column(JSONB)
