import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin


class AuthorizedScope(UUIDTimestampMixin, Base):
    """Explicitly approved assessment scope for a project (one-to-one with project)."""

    __tablename__ = "authorized_scopes"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    domains: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    cidrs: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    ports: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    paths: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    allow_private: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    revision: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_url_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=4)

