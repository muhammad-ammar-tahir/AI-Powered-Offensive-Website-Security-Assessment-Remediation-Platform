import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, require_role
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models import User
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
from app.services.projects import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])


class ScopeValidateOptions(BaseModel):
    allow_private: bool = False


def get_project_service() -> ProjectService:
    """Provide ProjectService instance (overridable in tests)."""
    return ProjectService()


@router.get("", response_model=PaginatedProjectsResponse)
async def list_projects(
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    environment: str | None = Query(default=None),
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    search: str | None = Query(default=None),
) -> PaginatedProjectsResponse:
    items, total = await service.list_projects(
        db,
        page=page,
        page_size=page_size,
        environment=environment,
        status_filter=status_filter,
        search=search,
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
    project_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project = await service.get_project_or_404(db, project_id)
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project = await service.update_project(
        db,
        project_id=project_id,
        payload=payload,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ProjectResponse.model_validate(project)


@router.delete("/{project_id}", response_model=ProjectResponse)
async def archive_project(
    project_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project = await service.archive_project(
        db,
        project_id=project_id,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ProjectResponse.model_validate(project)


@router.get("/{project_id}/scope", response_model=ScopeResponse)
async def get_project_scope(
    project_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScopeResponse:
    scope = await service.get_scope(db, project_id)
    return ScopeResponse.model_validate(scope)


@router.put("/{project_id}/scope", response_model=ScopeResponse)
async def update_project_scope(
    project_id: uuid.UUID,
    payload: ScopeUpdate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScopeResponse:
    scope = await service.update_scope(
        db,
        project_id=project_id,
        payload=payload,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ScopeResponse.model_validate(scope)


@router.post("/{project_id}/scope/validate", response_model=ScopeValidationResponse)
async def validate_project_scope(
    project_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    options: Annotated[ScopeValidateOptions | None, Body()] = None,
) -> ScopeValidationResponse:
    allow_private = options.allow_private if options is not None else False
    return await service.validate_scope(
        db,
        project_id=project_id,
        allow_private=allow_private,
        actor=current_user,
        client_ip=get_client_ip(request),
    )


@router.post("/{project_id}/scope/approve", response_model=ScopeResponse)
async def approve_project_scope(
    project_id: uuid.UUID,
    request: Request,
    head_user: Annotated[User, Depends(require_role(UserRole.HEAD))],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    options: Annotated[ScopeValidateOptions | None, Body()] = None,
) -> ScopeResponse:
    allow_private = options.allow_private if options is not None else False
    scope = await service.approve_scope(
        db,
        project_id=project_id,
        allow_private=allow_private,
        actor=head_user,
        client_ip=get_client_ip(request),
    )
    return ScopeResponse.model_validate(scope)


@router.get("/{project_id}/scan-config", response_model=ScanConfigResponse)
async def get_project_scan_config(
    project_id: uuid.UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScanConfigResponse:
    return await service.get_scan_config(db, project_id)


@router.put("/{project_id}/scan-config", response_model=ScanConfigResponse)
async def update_project_scan_config(
    project_id: uuid.UUID,
    payload: ScanConfigUpdate,
    request: Request,
    head_user: Annotated[User, Depends(require_role(UserRole.HEAD))],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScanConfigResponse:
    return await service.update_scan_config(
        db,
        project_id=project_id,
        payload=payload,
        actor=head_user,
        client_ip=get_client_ip(request),
    )
