import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.enums import AuditResult, ScanDepth, ScanExecutionMode, ScanProfileName


def redact_audit_details(details: dict[str, object] | None) -> dict[str, object] | None:
    """Only retain structured metadata, including when displaying legacy events."""
    if details is None:
        return None
    safe: dict[str, object] = {}
    for key, value in details.items():
        if key == "project_id" and isinstance(value, str):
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
            (key == "profile" and value in ScanProfileName)
            or (key == "depth" and value in ScanDepth)
            or (key == "execution_mode" and value in ScanExecutionMode)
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
