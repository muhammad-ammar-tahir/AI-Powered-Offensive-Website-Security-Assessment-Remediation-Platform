"""Bind directly seeded offline jobs to the fixture's approved project."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project, ScanJob
from app.repositories.projects import ProjectRepository
from app.services.projects import approved_scope_snapshot
from app.services.worker_supervisor import offline_evidence


async def bind_fixture_job(db: AsyncSession, project: Project, job: ScanJob) -> None:
    scope = await ProjectRepository.get_scope(db, project.id)
    profile = await ProjectRepository.get_scan_config(db, project.id)
    assert scope and profile
    job.profile_id = profile.id
    job.scope_snapshot = approved_scope_snapshot(project, scope)
    job.config_snapshot = {"execution_path": offline_evidence(job.execution_mode)["execution_path"]}
