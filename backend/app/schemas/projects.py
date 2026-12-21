import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from app.models.enums import ProjectStatus, ScanDepth, ScanProfileName


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=200)
    url: HttpUrl
    environment: str = Field(min_length=2, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    owner_id: uuid.UUID | None = None


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
    model_config = ConfigDict(extra="forbid")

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


# Keep identifiers aligned with the wizard's scanner-modules.ts.
CONFIG_MODULES = frozenset(
    {
        "nmap",
        "httpx",
        "whatweb",
        "zap",
        "nuclei",
        "semgrep",
        "gitleaks",
        "bandit",
        "trivy",
        "dependency-check",
        "testssl",
        "lynis",
        "zap-api",
        "openapi-tests",
    }
)


class ScanConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    depth: ScanDepth
    profile: ScanProfileName
    modules: list[str] = Field(min_length=1, max_length=len(CONFIG_MODULES))
    concurrency: int = Field(strict=True, ge=1, le=20)
    durationSeconds: int = Field(strict=True, ge=300, le=28800)
    rateLimit: int = Field(strict=True, ge=1, le=200)

    @field_validator("modules")
    @classmethod
    def validate_modules(cls, modules: list[str]) -> list[str]:
        unique = set(modules)
        if len(unique) != len(modules) or not unique <= CONFIG_MODULES:
            raise ValueError("Select supported modules without duplicates")
        return modules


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
