import uuid

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin
from app.models.enums import ScanDepth, ScanProfileName


class ScanProfile(UUIDTimestampMixin, Base):
    """Reusable or project-specific assessment configuration profile."""

    __tablename__ = "scan_profiles"

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name: Mapped[ScanProfileName] = mapped_column(
        SAEnum(
            ScanProfileName,
            name="scan_profile_name",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        nullable=False,
        default=ScanProfileName.PASSIVE,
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
    modules: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=1800)
    rate_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)

