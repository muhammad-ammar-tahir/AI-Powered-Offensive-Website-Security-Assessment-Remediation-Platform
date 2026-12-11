import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, require_role
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models import User
from app.models.enums import UserRole
from app.schemas.scans import (
    ProjectScansResponse,
    ScanDetailResponse,
    ScanEventResponse,
    ScanJobResponse,
    ScanLaunchRequest,
    ScanLaunchResponse,
)
from app.services.scans import ScanLaunchService

router = APIRouter(tags=["scans"])


@router.post(
    "/projects/{project_id}/scans",
    response_model=ScanLaunchResponse,
    status_code=status.HTTP_201_CREATED,
)
async def launch_project_scan(
    project_id: uuid.UUID,
    payload: ScanLaunchRequest,
    request: Request,
    head_user: Annotated[User, Depends(require_role(UserRole.HEAD))],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_confirm_risky: Annotated[str | None, Header(alias="X-Confirm-Risky")] = None,
) -> ScanLaunchResponse:
    """Launch a controlled scan for an approved project."""
    job = await ScanLaunchService.launch_scan(
        db,
        project_id=project_id,
        payload=payload,
        confirm_risky_header=x_confirm_risky,
        actor=head_user,
        client_ip=get_client_ip(request),
    )
    return ScanLaunchResponse(job_id=job.id, status=job.status)


@router.get("/projects/{project_id}/scans", response_model=ProjectScansResponse)
async def list_project_scans(
    project_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProjectScansResponse:
    """List scan jobs for a project."""
    jobs = await ScanLaunchService.list_project_scans(db, project_id=project_id)
    return ProjectScansResponse(
        items=[ScanJobResponse.model_validate(job) for job in jobs],
        total=len(jobs),
    )


@router.post("/scans/{job_id}/cancel", response_model=ScanJobResponse)
async def cancel_scan(
    job_id: uuid.UUID,
    request: Request,
    head_user: Annotated[User, Depends(require_role(UserRole.HEAD))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ScanJobResponse:
    """Abort a queued or running scan job."""
    job = await ScanLaunchService.cancel_scan(
        db,
        job_id=job_id,
        actor=head_user,
        client_ip=get_client_ip(request),
    )
    return ScanJobResponse.model_validate(job)


@router.get("/scans/{job_id}", response_model=ScanDetailResponse)
async def get_scan_detail(
    job_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> ScanDetailResponse:
    """Get scan job status and paginated scan events."""
    job, events, total = await ScanLaunchService.get_scan_detail(
        db, job_id=job_id, page=page, page_size=page_size
    )
    return ScanDetailResponse(
        job=ScanJobResponse.model_validate(job),
        events=[ScanEventResponse.model_validate(ev) for ev in events],
        events_total=total,
        page=page,
        page_size=page_size,
    )

