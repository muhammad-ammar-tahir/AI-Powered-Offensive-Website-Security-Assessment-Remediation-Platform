import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, require_job_runtime, require_role
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models import Project, ScanJob, User
from app.models.enums import UserRole
from app.repositories.scans import ScanRepository
from app.schemas.scans import (
    DashboardSummaryResponse,
    ProjectScansResponse,
    ScanDetailResponse,
    ScanEventResponse,
    ScanJobResponse,
    ScanLaunchRequest,
    ScanLaunchResponse,
)
from app.security import (
    get_readable_project,
    get_readable_scan_job,
    get_writable_project,
    get_writable_scan_job,
)
from app.services.scans import ScanLaunchService

router = APIRouter(tags=["scans"])


async def _job_responses(db: AsyncSession, jobs: list[ScanJob]) -> list[ScanJobResponse]:
    """Report the durable cleanup state independently of job termination."""
    states = await ScanRepository.cleanup_statuses(db, [job.id for job in jobs])
    return [
        ScanJobResponse.model_validate(job).model_copy(
            update={
                "cleanup_status": states[job.id][0],
                "cleanup_attempts": states[job.id][1],
            } if job.id in states else {}
        )
        for job in jobs
    ]


@router.post(
    "/projects/{project_id}/scans",
    dependencies=[Depends(require_job_runtime)],
    response_model=ScanLaunchResponse,
    status_code=status.HTTP_201_CREATED,
)
async def launch_project_scan(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    payload: ScanLaunchRequest,
    request: Request,
    head_user: Annotated[User, Depends(require_role(UserRole.HEAD))],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_confirm_risky: Annotated[str | None, Header(alias="X-Confirm-Risky")] = None,
) -> ScanLaunchResponse:
    """Launch a controlled scan for an approved project."""
    project, _ = project_and_user
    try:
        job = await ScanLaunchService.launch_scan(
            db,
            project_id=project.id,
            payload=payload,
            confirm_risky_header=x_confirm_risky,
            actor=head_user,
            client_ip=get_client_ip(request),
        )
    except HTTPException as exc:
        # Only service-controlled policy messages, never submitted fields or headers.
        if exc.status_code in {403, 409, 422}:
            logging.getLogger(__name__).warning(
                "Launch denied project=%s actor=%s reason=%s", project.id, head_user.id, exc.detail,
            )
        raise
    return ScanLaunchResponse(
        job_id=job.id,
        status=job.status,
        execution_mode=job.execution_mode,
    )


@router.get("/projects/{project_id}/scans", response_model=ProjectScansResponse)
async def list_project_scans(
    project_and_user: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProjectScansResponse:
    """List scan jobs for a project."""
    project, _ = project_and_user
    jobs = await ScanLaunchService.list_project_scans(db, project_id=project.id)
    return ProjectScansResponse(
        items=await _job_responses(db, jobs),
        total=len(jobs),
    )


@router.get("/dashboard/summary", response_model=DashboardSummaryResponse)
async def get_dashboard_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DashboardSummaryResponse:
    """Return scan counts broken down honestly by execution_mode."""
    summary = await ScanLaunchService.get_dashboard_summary(db, actor=current_user)
    return DashboardSummaryResponse(**summary)


@router.get("/scans", response_model=ProjectScansResponse)
async def list_all_scans(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProjectScansResponse:
    """List scan jobs visible to the authenticated user."""
    jobs = await ScanLaunchService.list_scans(db, actor=current_user)
    return ProjectScansResponse(
        items=await _job_responses(db, jobs),
        total=len(jobs),
    )


@router.post(
    "/scans/{job_id}/cancel",
    dependencies=[Depends(require_job_runtime)], response_model=ScanJobResponse,
)
async def cancel_scan(
    job_and_user: Annotated[tuple[ScanJob, User], Depends(get_writable_scan_job)],
    request: Request,
    head_user: Annotated[User, Depends(require_role(UserRole.HEAD))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ScanJobResponse:
    """Abort a queued or running scan job."""
    job, _ = job_and_user
    aborted = await ScanLaunchService.cancel_scan(
        db,
        job_id=job.id,
        actor=head_user,
        client_ip=get_client_ip(request),
    )
    return (await _job_responses(db, [aborted]))[0]


@router.get("/scans/{job_id}", response_model=ScanDetailResponse)
async def get_scan_detail(
    job_and_user: Annotated[tuple[ScanJob, User], Depends(get_readable_scan_job)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None),
) -> ScanDetailResponse:
    """Get scan job status and paginated/cursor-based scan events."""
    job, _ = job_and_user
    loaded_job, events, total, next_cursor = await ScanLaunchService.get_scan_detail(
        db, job_id=job.id, page=page, page_size=page_size, cursor=cursor
    )
    return ScanDetailResponse(
        job=(await _job_responses(db, [loaded_job]))[0],
        events=[ScanEventResponse.model_validate(ev) for ev in events],
        events_total=total,
        page=page,
        page_size=page_size,
        next_cursor=next_cursor,
    )
