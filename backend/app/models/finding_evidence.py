import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin


class FindingEvidence(UUIDTimestampMixin, Base):
    """Scanner-captured evidence associated with a finding (with redaction metadata)."""

    __tablename__ = "finding_evidences"

    finding_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("findings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    redacted: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

