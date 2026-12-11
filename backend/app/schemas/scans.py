import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ScanDepth, ScanProfileName, ScanStatus


class ScanLaunchRequest(BaseModel):
    depth: ScanDepth
    profile: ScanProfileName
    modules: list[str] = Field(min_length=1)
    concurrency: int = Field(ge=1, le=64)
    durationSeconds: int = Field(ge=60, le=86400)
    rateLimit: int = Field(ge=1, le=1000)
    acknowledgeRisk: bool = False


class ScanLaunchResponse(BaseModel):
    job_id: uuid.UUID
    status: ScanStatus


class ScanEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    timestamp: datetime
    scanner: str
    level: str
    message: str


class ScanJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    profile_id: uuid.UUID | None
    created_by: uuid.UUID | None
    depth: ScanDepth
    profile: ScanProfileName
    status: ScanStatus
    stage: str
    progress: int
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ScanDetailResponse(BaseModel):
    job: ScanJobResponse
    events: list[ScanEventResponse]
    events_total: int
    page: int
    page_size: int


class ProjectScansResponse(BaseModel):
    items: list[ScanJobResponse]
    total: int

