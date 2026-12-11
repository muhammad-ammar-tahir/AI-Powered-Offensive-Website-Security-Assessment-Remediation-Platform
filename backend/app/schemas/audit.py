import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import AuditResult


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


class PaginatedAuditLogsResponse(BaseModel):
    items: list[AuditLogResponse]
    next_cursor: str | None

