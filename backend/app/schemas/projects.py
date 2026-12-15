import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.models.enums import ProjectStatus, ScanDepth, ScanProfileName


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    url: HttpUrl
    environment: str = Field(min_length=2, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    owner_id: uuid.UUID | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    url: HttpUrl | None = None
    environment: str | None = Field(default=None, min_length=2, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    owner_id: uuid.UUID | None = None
    status: ProjectStatus | None = None


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    url: str
    environment: str
    description: str | None
    owner_id: uuid.UUID | None
    status: ProjectStatus
    scope_summary: str | None
    last_scan_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PaginatedProjectsResponse(BaseModel):
    items: list[ProjectResponse]
    total: int
    page: int
    page_size: int


class ScopeUpdate(BaseModel):
    domains: list[str] = Field(default_factory=list)
    cidrs: list[str] = Field(default_factory=list)
    ports: list[int] = Field(default_factory=list)
    paths: list[str] = Field(default_factory=list)
    allow_private: bool = False


class ScopeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    domains: list[str]
    cidrs: list[str]
    ports: list[int]
    paths: list[str]
    allow_private: bool
    revision: int
    approved: bool
    approved_url_fingerprint: str | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ScopeCheckResult(BaseModel):
    name: str
    passed: bool
    detail: str


class ScopeValidationResponse(BaseModel):
    valid: bool
    checks: list[ScopeCheckResult]
    errors: list[str]


class ScanConfigUpdate(BaseModel):
    depth: ScanDepth
    profile: ScanProfileName
    modules: list[str] = Field(min_length=1)
    concurrency: int = Field(ge=1, le=64)
    durationSeconds: int = Field(ge=60, le=86400)
    rateLimit: int = Field(ge=1, le=1000)


class ScanConfigResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    depth: ScanDepth
    profile: ScanProfileName
    modules: list[str]
    concurrency: int
    durationSeconds: int
    rateLimit: int
    created_at: datetime
    updated_at: datetime

