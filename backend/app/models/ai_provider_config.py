from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AiProviderConfig(Base):
    """Singleton AI provider configuration (id=1 enforced by check constraint)."""

    __tablename__ = "ai_provider_configs"
    __table_args__ = (CheckConstraint("id = 1", name="ck_ai_provider_configs_single_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, default="gemini")
    encrypted_api_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    masked_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    redaction_policy: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: ["tokens", "cookies", "passwords", "api_keys", "pii"],
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

