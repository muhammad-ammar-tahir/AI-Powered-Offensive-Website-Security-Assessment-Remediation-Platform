from sqlalchemy import Enum as SAEnum
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDTimestampMixin
from app.models.enums import UserRole


class Role(UUIDTimestampMixin, Base):
    """Role definition mapped to the user_role enum."""

    __tablename__ = "roles"

    name: Mapped[UserRole] = mapped_column(
        SAEnum(
            UserRole,
            name="user_role",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=True,
        ),
        unique=True,
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)

