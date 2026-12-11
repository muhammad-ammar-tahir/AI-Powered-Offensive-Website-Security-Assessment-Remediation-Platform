"""
DEV ONLY — Development database seed script.

Creates two local development users (head@local / dev@local, password: "devpassword")
and one demo project. Never run in production.
"""

import asyncio
import sys
from pathlib import Path

from sqlalchemy import select

# Ensure backend/ is on sys.path when invoked as `python scripts/seed_dev.py`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.core.security import password_hash
from app.db.session import AsyncSessionLocal
from app.models import AuthorizedScope, Project, Role, User
from app.models.enums import ProjectStatus, UserRole


async def seed() -> None:
    settings = get_settings()
    if settings.APP_ENV.lower() == "production":
        raise RuntimeError("Refusing to run dev seed script when APP_ENV=production.")

    async with AsyncSessionLocal() as session:
        for role_enum, desc in [
            (UserRole.HEAD, "Security Head / Administrator"),
            (UserRole.DEVELOPER, "Developer / Remediation Assignee"),
        ]:
            existing_role = (
                await session.execute(select(Role).where(Role.name == role_enum))
            ).scalar_one_or_none()
            if existing_role is None:
                session.add(Role(name=role_enum, description=desc))

        await session.flush()

        head_role = (
            await session.execute(select(Role).where(Role.name == UserRole.HEAD))
        ).scalar_one()
        dev_role = (
            await session.execute(select(Role).where(Role.name == UserRole.DEVELOPER))
        ).scalar_one()

        dev_password_hashed = password_hash("devpassword")

        head_user = (
            await session.execute(select(User).where(User.email == "head@local"))
        ).scalar_one_or_none()
        if head_user is None:
            head_user = User(
                email="head@local",
                name="Security Head (Dev)",
                password_hash=dev_password_hashed,
                role=UserRole.HEAD,
                role_id=head_role.id,
                is_active=True,
            )
            session.add(head_user)

        dev_user = (
            await session.execute(select(User).where(User.email == "dev@local"))
        ).scalar_one_or_none()
        if dev_user is None:
            dev_user = User(
                email="dev@local",
                name="Developer (Dev)",
                password_hash=dev_password_hashed,
                role=UserRole.DEVELOPER,
                role_id=dev_role.id,
                is_active=True,
            )
            session.add(dev_user)

        await session.flush()

        demo_project = (
            await session.execute(
                select(Project).where(Project.name == "Demo Staging Web App")
            )
        ).scalar_one_or_none()
        if demo_project is None:
            demo_project = Project(
                name="Demo Staging Web App",
                url="https://staging.example.internal",
                environment="staging",
                description="DEV ONLY seeded demo project",
                owner_id=head_user.id,
                status=ProjectStatus.ACTIVE,
                scope_summary="staging.example.internal (ports 80, 443)",
            )
            session.add(demo_project)
            await session.flush()

            session.add(
                AuthorizedScope(
                    project_id=demo_project.id,
                    domains=["staging.example.internal"],
                    cidrs=[],
                    ports=[80, 443],
                    paths=["/"],
                    approved=True,
                    approved_by=head_user.id,
                )
            )

        await session.commit()
        print("DEV seed completed: head@local, dev@local, and Demo Staging Web App ready.")


if __name__ == "__main__":
    asyncio.run(seed())

