from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

from app.models.enums import Confidence, FindingStatus, Severity


class BatchSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    actor_id: UUID
    created_at: datetime
    source: str
    source_sha256: str
    parser_version: str
    status: Literal["parsed", "partial"]
    warnings: list[str]
    rejected_lines: list[int]
    synthetic: Literal[True]
    redaction_version: Literal[1]
    eligible_for_metrics: Literal[False] = False
    coverage: Literal["unavailable"] = "unavailable"


class StoredObservation(BaseModel):
    evidence_ref: UUID
    expires_at: datetime
    deleted_at: datetime | None
    retention_status: Literal["available", "expired", "deleted", "withheld"]
    model_config = ConfigDict(from_attributes=True)
    ordinal: int
    kind: Literal["issue", "inventory", "review"]
    finding_id: UUID | None
    evidence: dict[str, object]


class BatchDetail(BatchSummary):
    observations: list[StoredObservation]


class ImportedFinding(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    title: str
    severity: Severity
    status: FindingStatus
    status_revision: int
    risk_expires_at: datetime | None
    confidence: Confidence
    component: str
    scanner: str
    first_seen: datetime
    last_seen: datetime
    assigned_to: UUID | None
    regressed: bool
    synthetic: Literal[True] = True


class ImportedFindingDetail(ImportedFinding):
    batch: BatchSummary
    observation: StoredObservation


class GroupMember(BaseModel):
    finding_id: UUID
    batch_id: UUID
    ordinal: int
    source: str
    rule: str
    confidence: Confidence
    source_confidence: str | None
    source_severity: str | None
    mapped_severity: Severity | None
    cwe: str | None


class FindingGroup(BaseModel):
    project_id: UUID
    group_id: str
    policy_version: Literal["correlation/1"] = "correlation/1"
    synthetic: Literal[True] = True
    merge_reason: str
    review_reasons: list[str]
    members: list[GroupMember]


class ImportedFindingPage(BaseModel):
    findings: list[ImportedFinding]
    groups: list[FindingGroup]
    total: int
    matched: int
    sources: list[str]
    offset: int


class FindingDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0, strict=True)
    status: FindingStatus
    batch_id: UUID
    reviewed: StrictBool
    rationale: Literal[
        "remediation_verified",
        "compensating_controls",
        "temporary_exception",
        "issue_reproduced",
        "acceptance_withdrawn",
    ]
    expires_at: AwareDatetime | None = None


class FindingHistoryEvent(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    project_id: UUID
    finding_id: UUID
    revision: int
    from_status: FindingStatus
    to_status: FindingStatus
    confidence: Confidence
    actor_id: UUID | None
    timestamp: datetime
    rationale: str
    batch_id: UUID
    affected_version: str | None
    reviewed: bool
    expires_at: datetime | None
    audit_id: UUID
