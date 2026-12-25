"""Owner-side account maintenance. Never installed in the release API image."""

import argparse
import asyncio
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models import Role, User
from app.models.enums import UserRole
from app.services.audit import AuditService


async def change_role(db: AsyncSession, user_id: UUID, role: UserRole) -> None:
    """Require an independently authorized operator and audit in the same transaction."""
    await db.execute(text("SET LOCAL ROLE aegis_owner"))
    user = await db.get(User, user_id, with_for_update=True, populate_existing=True)
    if not user:
        raise ValueError("Unknown user")
    if user.role == role:
        return
    user.role_id = await db.scalar(select(Role.id).where(Role.name == role))
    user.role = role
    action = "role.changed.head" if role == UserRole.HEAD else "role.changed.developer"
    await AuditService.event(db, None, action, user_id)


async def main() -> None:
    import os

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user", type=UUID)
    parser.add_argument("role", choices=[r.value for r in UserRole])
    args = parser.parse_args()
    engine = create_async_engine(os.environ["AEGIS_MAINTENANCE_URL"])
    try:
        async with AsyncSession(engine) as db, db.begin():
            await change_role(db, args.user, UserRole(args.role))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception:
        raise SystemExit("Role maintenance failed. Check account and owner access.") from None
