import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.enums import (
    AuditResult,
    FindingStatus,
    ScanDepth,
    ScanExecutionMode,
    ScanProfileName,
)


def redact_audit_details(details: dict[str, object] | None) -> dict[str, object] | None:
    """Only retain structured metadata, including when displaying legacy events."""
    if details is None:
        return None
    safe: dict[str, object] = {}
    for key, value in details.items():
        if key in {"project_id", "finding_batch_id", "task_owner", "task_finding"} and isinstance(
            value, str
        ):
            try:
                safe[key] = str(uuid.UUID(value))
            except ValueError:
                continue
        elif (
            (
                key
                in {
                    "domains",
                    "cidrs",
                    "stale_threshold_seconds",
                    "module_count",
                    "finding_revision",
                    "task_revision",
                    "task_progress",
                    "concurrency",
                    "durationSeconds",
                    "rateLimit",
                }
                and type(value) is int
            )
            or key in {"valid", "remember", "is_security_assessment"}
            and isinstance(value, bool)
        ):
            safe[key] = value
        elif key == "fields" and isinstance(value, list):
            safe[key] = [
                v
                for v in value
                if isinstance(v, str)
                and v in {"name", "url", "environment", "description", "owner_id", "status"}
            ]
        elif isinstance(value, str) and (
            (key == "reason" and value in {
                "project_inactive", "role_revoked", "approval_changed", "configuration_changed",
                "limit_reduced", "consent_stale", "budget_expired",
            })
            or (key in {"finding_from", "finding_to"} and value in FindingStatus)
            or (key == "profile" and value in ScanProfileName)
            or (key == "depth" and value in ScanDepth)
            or (key == "execution_mode" and value in ScanExecutionMode)
            or (key == "coverage" and value == "unavailable")
            or (
                key == "execution_path"
                and value in {"local_fixture", "fake_supervisor", "rejected"}
            )
        ):
            safe[key] = value
    return safe


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    timestamp: datetime
    actor_id: uuid.UUID | None
    actor_email: str
    action: str
    target: str
    ip: str
    result: AuditResult
    details: dict[str, object] | None
    hash_chain: str

    _sanitize = field_validator("details")(redact_audit_details)


class PaginatedAuditLogsResponse(BaseModel):
    items: list[AuditLogResponse]
    next_cursor: str | None


class AuditChainVerification(BaseModel):
    """One-based diagnostic positions only. No event content or chain material."""

    status: Literal["valid", "discontinuity"]
    checked: int
    first_discontinuity: int | None = None
