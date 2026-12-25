"""One revisioned assignment per imported finding. No finding status mutations."""

from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Nullable, Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Finding, ImportObservation, ProjectMember, RemediationTask, User
from app.models.enums import AuditResult
from app.services.audit import AuditService

Task = RemediationTask
type State = Literal["assigned", "in_progress", "awaiting_review", "approved", "changes_requested"]


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_revision: int = Field(strict=True, ge=0)
    assignee_id: UUID
    due_date: date
    rationale: str = Field(min_length=1, max_length=500)


class Progress(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1)
    progress: int = Field(strict=True, ge=0, le=100)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=1)
    decision: Literal["approved", "changes_requested"]


class Member(BaseModel):
    id: UUID
    name: str


class TaskView(BaseModel):
    id: UUID
    project_id: UUID
    finding_id: UUID
    assignee_id: UUID | None
    status: State
    progress: int
    revision: int
    due_date: date
    rationale: str
    overdue: bool
    updated_at: datetime


def view(t: Task, project: UUID, owner: UUID | None) -> TaskView:
    assert t.due_date and t.notes
    return TaskView(
        id=t.id,
        project_id=project,
        finding_id=t.finding_id,
        assignee_id=owner,
        status=t.status,
        progress=t.progress,
        revision=t.revision,
        due_date=t.due_date,
        rationale=t.notes,
        updated_at=t.updated_at,
        overdue=t.status != "approved" and t.due_date < datetime.now(UTC).date(),
    )


async def members(db: AsyncSession, project: UUID) -> list[Member]:
    rows = await db.execute(
        select(User.id, User.name)
        .join(ProjectMember, ProjectMember.user_id == User.id)
        .where(ProjectMember.project_id == project, User.is_active.is_(True))
        .order_by(User.name, User.id)
    )
    return [Member(id=i, name=n) for i, n in rows]


def _visible_tasks(project: UUID) -> Select[RemediationTask, UUID | None]:
    return (
        select(Task, Nullable(User.id))
        .join(Finding, Finding.id == Task.finding_id)
        .outerjoin(
            ProjectMember,
            (Task.membership_id == ProjectMember.id)
            & (ProjectMember.project_id == project)
            & (ProjectMember.user_id == Task.assignee_id),
        )
        .outerjoin(User, (User.id == ProjectMember.user_id) & User.is_active.is_(True))
        .where(Finding.project_id == project, Task.revision > 0)
    )


async def owners(db: AsyncSession, project: UUID, ids: list[UUID]) -> dict[UUID, UUID | None]:
    if not ids:
        return {}
    rows = await db.execute(_visible_tasks(project).where(Task.finding_id.in_(ids)))
    return {task.finding_id: owner for task, owner in rows}


async def listing(
    db: AsyncSession, project: UUID, finding: UUID | None, offset: int, limit: int
) -> list[TaskView]:
    stmt = _visible_tasks(project)
    if finding:
        stmt = stmt.where(Task.finding_id == finding)
    rows = await db.execute(stmt.order_by(Task.due_date, Task.id).offset(offset).limit(limit))
    return [view(t, project, owner) for t, owner in rows]


async def change(
    db: AsyncSession,
    project: UUID,
    finding: UUID,
    actor: User,
    body: Assignment | Progress | Review,
) -> TaskView:
    # Serialize even the first assignment; refresh the task after waiting on the finding.
    found = await db.scalar(
        select(Finding.id)
        .join(ImportObservation, ImportObservation.finding_id == Finding.id)
        .where(
            Finding.project_id == project,
            Finding.id == finding,
            Finding.scan_job_id.is_(None),
            ImportObservation.project_id == project,
        )
        .with_for_update(of=Finding)
    )
    if not found:
        raise HTTPException(404, "Imported finding unavailable")
    task = await db.scalar(
        select(Task)
        .where(Task.finding_id == finding, Task.revision > 0)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (task.revision if task else 0) != body.expected_revision:
        raise HTTPException(409, "Task changed. Reload before editing.")
    owner = body.assignee_id if isinstance(body, Assignment) else task.assignee_id if task else None
    member = await db.scalar(
        select(ProjectMember.id)
        .join(User, ProjectMember.user_id == User.id)
        .where(ProjectMember.project_id == project, User.id == owner, User.is_active.is_(True))
        .with_for_update(read=True)
    )
    if isinstance(body, Assignment):
        if not member:
            raise HTTPException(422, "Choose an active project member")
        if not task:
            task = Task(finding_id=finding)
            db.add(task)
        task.assignee_id = owner
        task.membership_id = member
        task.notes = body.rationale
        task.due_date = body.due_date
        task.status = "assigned"
        task.progress = 0
    elif not task or not member or member != task.membership_id:
        raise HTTPException(409, "Reassignment required")
    elif isinstance(body, Progress):
        if owner != actor.id:
            raise HTTPException(403, "Only the assignee can update progress")
        if task.status in ("awaiting_review", "approved"):
            raise HTTPException(409, "Task already submitted")
        task.progress = body.progress
        task.status = "awaiting_review" if body.progress == 100 else "in_progress"
    else:
        if owner == actor.id:
            raise HTTPException(403, "Independent review required")
        if task.status != "awaiting_review":
            raise HTTPException(409, "Task has not been submitted")
        task.status = body.decision
        if task.status == "changes_requested":
            task.progress = 0
    task.revision = body.expected_revision + 1
    task.updated_at = datetime.now(UTC)
    await db.flush()
    await AuditService.record(
        db,
        actor_id=actor.id,
        actor_email=actor.email,
        action="remediation." + task.status,
        target=str(task.id),
        ip="withheld",
        result=AuditResult.SUCCESS,
        details={
            "project_id": str(project),
            "task_owner": str(owner),
            "task_finding": str(finding),
            "task_revision": task.revision,
            "task_progress": task.progress,
        },
    )
    result = view(task, project, owner)
    await db.commit()
    return result
