from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models import Project, User
from app.models.enums import ProjectStatus, UserRole
from app.schemas.projects import (
    PaginatedProjectsResponse,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
    ScanConfigResponse,
    ScanConfigUpdate,
    ScopeResponse,
    ScopeUpdate,
    ScopeValidationResponse,
)
from app.security import (
    get_owned_project,
    get_readable_project,
    get_writable_project,
)
from app.security.project_access import require_project_head
from app.services.projects import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])


class ScopeValidateOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allow_private: bool = False
    expected_revision: int | None = Field(default=None, ge=1)


def get_project_service() -> ProjectService:
    """Provide ProjectService instance (overridable in tests)."""
    return ProjectService()


@router.get("", response_model=PaginatedProjectsResponse)
async def list_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    environment: str | None = Query(default=None),
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    search: str | None = Query(default=None),
) -> PaginatedProjectsResponse:
    accessible_user_id = None if current_user.role == UserRole.HEAD else current_user.id
    items, total = await service.list_projects(
        db,
        page=page,
        page_size=page_size,
        environment=environment,
        status_filter=status_filter,
        search=search,
        accessible_user_id=accessible_user_id,
    )
    return PaginatedProjectsResponse(
        items=[ProjectResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project = await service.create_project(
        db,
        payload=payload,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ProjectResponse.model_validate(project)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_and_user: Annotated[tuple[Project, User], Depends(get_readable_project)],
) -> ProjectResponse:
    project, _ = project_and_user
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    payload: ProjectUpdate,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project, current_user = project_and_user
    updated = await service.update_project(
        db,
        project_id=project.id,
        payload=payload,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ProjectResponse.model_validate(updated)


@router.delete("/{project_id}", response_model=ProjectResponse)
async def archive_project(
    project_and_user: Annotated[tuple[Project, User], Depends(get_owned_project)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project, current_user = project_and_user
    archived = await service.archive_project(
        db,
        project_id=project.id,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ProjectResponse.model_validate(archived)


@router.get("/{project_id}/scope", response_model=ScopeResponse)
async def get_project_scope(
    project_and_user: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScopeResponse:
    project, _ = project_and_user
    scope = await service.get_scope(db, project.id)
    return ScopeResponse.model_validate(scope)


@router.put("/{project_id}/scope", response_model=ScopeResponse)
async def update_project_scope(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    payload: ScopeUpdate,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScopeResponse:
    project, current_user = project_and_user
    scope = await service.update_scope(
        db,
        project_id=project.id,
        payload=payload,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ScopeResponse.model_validate(scope)


@router.post("/{project_id}/scope/validate", response_model=ScopeValidationResponse)
async def validate_project_scope(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    options: Annotated[ScopeValidateOptions | None, Body()] = None,
) -> ScopeValidationResponse:
    project, current_user = project_and_user
    allow_private = options.allow_private if options is not None else False
    return await service.validate_scope(
        db,
        project_id=project.id,
        allow_private=allow_private,
        actor=current_user,
        client_ip=get_client_ip(request),
    )


@router.post("/{project_id}/scope/approve", response_model=ScopeResponse)
async def approve_project_scope(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    request: Request,
    head_user: Annotated[User, Depends(require_project_head)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    options: Annotated[ScopeValidateOptions | None, Body()] = None,
) -> ScopeResponse:
    project, _ = project_and_user
    allow_private = options.allow_private if options is not None else False
    scope = await service.approve_scope(
        db,
        project_id=project.id,
        allow_private=allow_private,
        actor=head_user,
        client_ip=get_client_ip(request),
        expected_revision=options.expected_revision if options else None,
    )
    return ScopeResponse.model_validate(scope)


@router.get("/{project_id}/scan-config", response_model=ScanConfigResponse)
async def get_project_scan_config(
    project_and_user: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScanConfigResponse:
    project, _ = project_and_user
    return await service.get_scan_config(db, project.id)


@router.put("/{project_id}/scan-config", response_model=ScanConfigResponse)
async def update_project_scan_config(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    payload: ScanConfigUpdate,
    request: Request,
    head_user: Annotated[User, Depends(require_project_head)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    expected_updated_at: Annotated[AwareDatetime | None, Query()] = None,
) -> ScanConfigResponse:
    project, _ = project_and_user
    return await service.update_scan_config(
        db,
        project_id=project.id,
        payload=payload,
        expected_updated_at=expected_updated_at,
        actor=head_user,
        client_ip=get_client_ip(request),
    )
