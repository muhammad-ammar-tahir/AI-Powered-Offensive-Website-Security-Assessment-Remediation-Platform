import logging
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, require_role
from app.db.session import get_db
from app.models import Project, ProjectMember, ScanJob, User
from app.models.enums import UserRole

require_project_head = require_role(UserRole.HEAD)


def visible_project_ids(user_id: uuid.UUID) -> Select[uuid.UUID]:
    """Recheck active role, ownership and membership for lists and individual reads."""
    member = select(ProjectMember.id).where(
        ProjectMember.project_id == Project.id, ProjectMember.user_id == user_id,
    ).exists()
    return select(Project.id).join(User, User.id == user_id).where(
        User.is_active.is_(True),
        or_(User.role == UserRole.HEAD, Project.owner_id == User.id, member),
    )


async def has_project_access(db: AsyncSession, user: User, project_id: uuid.UUID) -> bool:
    allowed = await db.scalar(visible_project_ids(user.id).where(Project.id == project_id))
    if allowed is None:
        logging.getLogger(__name__).warning(
            "Access denied reason=project_access_revoked project=%s actor=%s", project_id, user.id,
        )
    return allowed is not None


async def require_project_read(
    db: AsyncSession,
    user: User,
    project: Project,
) -> Project:
    """Allow HEAD, project owner, or explicit project member to read project/scans."""
    if await has_project_access(db, user, project.id):
        return project
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have read access to this project",
    )


async def require_project_write(
    db: AsyncSession,
    user: User,
    project: Project,
) -> Project:
    """Allow HEAD, project owner, or project member to mutate non-admin project resources."""
    if await has_project_access(db, user, project.id):
        return project
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have write access to this project",
    )


def require_project_owner(
    user: User,
    project: Project,
) -> Project:
    """Allow only HEAD or the project owner (e.g., for archiving/deleting)."""
    if user.role == UserRole.HEAD or project.owner_id == user.id:
        return project
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only the project owner or Head of Security may perform this action",
    )


async def _load_project_or_404(db: AsyncSession, project_id: uuid.UUID) -> Project:
    project = (
        await db.execute(select(Project).where(Project.id == project_id))
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


async def get_readable_project(
    project_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> tuple[Project, User]:
    project = await _load_project_or_404(db, project_id)
    await require_project_read(db, current_user, project)
    return project, current_user


async def get_writable_project(
    project_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> tuple[Project, User]:
    project = await _load_project_or_404(db, project_id)
    await require_project_write(db, current_user, project)
    return project, current_user


async def get_owned_project(
    project_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> tuple[Project, User]:
    project = await _load_project_or_404(db, project_id)
    require_project_owner(current_user, project)
    return project, current_user


async def _load_scan_and_project_or_404(
    db: AsyncSession,
    job_id: uuid.UUID,
) -> tuple[ScanJob, Project]:
    job = (
        await db.execute(select(ScanJob).where(ScanJob.id == job_id))
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan job not found")
    project = await _load_project_or_404(db, job.project_id)
    return job, project


async def get_readable_scan_job(
    job_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> tuple[ScanJob, User]:
    job, project = await _load_scan_and_project_or_404(db, job_id)
    await require_project_read(db, current_user, project)
    return job, current_user


async def get_writable_scan_job(
    job_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> tuple[ScanJob, User]:
    job, project = await _load_scan_and_project_or_404(db, job_id)
    await require_project_write(db, current_user, project)
    return job, current_user

