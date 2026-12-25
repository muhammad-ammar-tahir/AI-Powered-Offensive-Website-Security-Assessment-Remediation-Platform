import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ScanDepth, ScanExecutionMode, ScanProfileName, ScanStatus
from app.schemas.projects import ScanConfigUpdate


class ScanLaunchRequest(ScanConfigUpdate):
    acknowledgeRisk: bool = Field(default=False, strict=True)
    execution_mode: ScanExecutionMode


class ScanLaunchResponse(BaseModel):
    job_id: uuid.UUID
    status: ScanStatus
    execution_mode: ScanExecutionMode
    coverage: Literal["unavailable"] = "unavailable"
    is_security_assessment: Literal[False] = False


class ScanEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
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
    execution_mode: ScanExecutionMode
    stage: str
    progress: int
    started_at: datetime | None
    finished_at: datetime | None
    result_summary: dict[str, object] | None = None
    cleanup_attempts: int = Field(default=0, ge=0)
    cleanup_status: Literal["awaiting_terminal", "pending", "completed"] | None = None
    last_heartbeat_at: datetime | None = None
    dispatch_attempts: int = 0
    last_dispatch_error: str | None = None
    worker_id: str | None = None
    container_id: str | None = None
    modules: list[str] = Field(default_factory=list)
    concurrency: int = 1
    duration_seconds: int = 60
    rate_limit: int = 1
    acknowledge_risk: bool = False
    created_at: datetime
    updated_at: datetime


class ScanDetailResponse(BaseModel):
    job: ScanJobResponse
    events: list[ScanEventResponse]
    events_total: int
    page: int
    page_size: int
    next_cursor: str | None = None


class WsEventEnvelope(BaseModel):
    event_id: str
    job_id: str
    type: Literal["scan.stage", "scan.log", "scan.finding", "scan.completed"]
    status: str
    payload: dict[str, object]
    created_at: str
    ts: str | None = None


class ProjectScansResponse(BaseModel):
    items: list[ScanJobResponse]
    total: int


class DashboardSummaryResponse(BaseModel):
    real_completed_scans: int
    orchestration_test_completed_scans: int
    simulation_completed_scans: int
    running_scans: int
    queued_scans: int

