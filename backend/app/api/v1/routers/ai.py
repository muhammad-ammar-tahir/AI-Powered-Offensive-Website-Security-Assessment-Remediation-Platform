"""Head-only management of the caller's own credential."""

from datetime import datetime
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_provider_runtime, require_role
from app.db.session import get_db
from app.models import AiProviderConfig, User
from app.models.enums import UserRole
from app.services.ai_credentials import KeyUnavailable, seal, unseal
from app.services.ai_providers import Provider, Result, Status, configured, model_for
from app.services.audit import AuditService

router = APIRouter(prefix="/ai/config", tags=["AI settings"])
Head = Annotated[User, Depends(require_role(UserRole.HEAD))]
DB = Annotated[AsyncSession, Depends(get_db)]

MASK = "••••••••"


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    stripAuthHeaders: Literal[True] = True
    maskCookies: Literal[True] = True
    redactTokensAndKeys: Literal[True] = True
    maskInternalIps: Literal[True] = True


class SaveConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    provider: Provider
    apiKey: SecretStr | None = Field(default=None, min_length=1, max_length=4096)
    enabled: StrictBool
    redactionPolicy: Policy = Field(default_factory=Policy)
    baseUrl: Literal["http://localhost:11434", "http://127.0.0.1:11434", ""] | None = None


class Metadata(BaseModel):
    provider: Provider = "gemini"
    modelConfigured: bool = False
    maskedKey: str = ""
    updatedAt: datetime | None = None
    enabled: bool = False
    redactionPolicy: Policy = Field(default_factory=Policy)
    state: Literal["empty", "enabled", "disabled", "locked", "revoked"] = "empty"
    baseUrl: str | None = None


async def owned(db: AsyncSession, user: User, *, write: bool = False) -> AiProviderConfig | None:
    if write:
        # Serialize creation as well as updates for this account.
        await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    return await db.scalar(select(AiProviderConfig).where(AiProviderConfig.owner_id == user.id))


def metadata(row: AiProviderConfig, user: User) -> Metadata:
    result = Metadata.model_validate({"provider": row.provider, "updatedAt": row.updated_at})
    result.modelConfigured = model_for(row.provider, row.base_url) is not None
    if row.provider == "ollama":
        result.baseUrl = row.base_url
    elif row.encrypted_api_key:
        result.maskedKey = MASK
        try:
            unseal(user.id, row.provider, row.encrypted_api_key)
        except KeyUnavailable:
            result.state = "locked"
            return result
    else:
        result.state = "revoked"
        return result
    result.enabled = row.enabled
    result.state = "enabled" if row.enabled else "disabled"
    return result


@router.get("")
async def get_config(user: Head, db: DB) -> Metadata:
    row = await owned(db, user)
    return metadata(row, user) if row else Metadata()


@router.put("", dependencies=[Depends(require_provider_runtime)])
async def save_config(payload: SaveConfig, user: Head, db: DB) -> Metadata:
    row = await owned(db, user, write=True)
    action = "ai.config.created" if not row else "ai.config.updated"
    if not row:
        row = AiProviderConfig(owner_id=user.id)
        db.add(row)
    if payload.provider == "ollama":
        if payload.apiKey is not None:
            raise HTTPException(422, "Local configuration takes no credential")
        row.base_url = payload.baseUrl or "http://127.0.0.1:11434"
        row.encrypted_api_key = None
    else:
        if payload.baseUrl is not None:
            raise HTTPException(422, "Custom provider endpoints are unsupported")
        row.base_url = None
        if payload.apiKey is not None:
            key = payload.apiKey.get_secret_value()
            if not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
                raise HTTPException(422, "Invalid credential")
            try:
                row.encrypted_api_key = seal(user.id, payload.provider, key.encode())
            except KeyUnavailable:
                raise HTTPException(503, "Installation key unavailable") from None
        elif not row.encrypted_api_key or row.provider != payload.provider:
            raise HTTPException(422, "A new credential is required")
        elif payload.enabled and metadata(row, user).state == "locked":
            raise HTTPException(503, "Credential locked")
    row.masked_key = MASK if row.encrypted_api_key else None
    row.provider = payload.provider
    row.enabled = payload.enabled
    await db.flush()
    await db.refresh(row)
    result = metadata(row, user)
    await AuditService.event(db, user.id, action, user.id)
    await db.commit()
    return result


class StopConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["disable", "revoke"]


@router.patch("")
async def stop_config(payload: StopConfig, user: Head, db: DB) -> Metadata:
    row = await owned(db, user, write=True)
    if not row:
        raise HTTPException(404, "No configuration")
    row.enabled = False
    if payload.action == "revoke":
        row.encrypted_api_key = None
        row.masked_key = None
    await db.flush()
    await db.refresh(row)
    result = metadata(row, user)
    action = "ai.config.revoked" if payload.action == "revoke" else "ai.config.disabled"
    await AuditService.event(db, user.id, action, user.id)
    await db.commit()
    return result


@router.delete("", status_code=204)
async def delete_config(user: Head, db: DB) -> Response:
    row = await owned(db, user, write=True)
    if row:
        await db.delete(row)
        await AuditService.event(db, user.id, "ai.config.deleted", user.id)
        await db.commit()
    return Response(status_code=204)


class Availability(BaseModel):
    ok: bool
    latencyMs: int
    message: Status


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider
    consent: StrictBool


@router.post("/test", dependencies=[Depends(require_provider_runtime)])
async def availability(user: Head, db: DB, permission: Probe) -> Availability:
    start = monotonic()
    if not permission.consent:
        raise HTTPException(403, "Permission declined")
    row = await owned(db, user)
    if not row or row.provider != permission.provider:
        raise HTTPException(409, "Provider changed")
    adapter = configured(row, user.id)
    # Release the connection before waiting for a provider.
    await db.rollback()
    result = adapter if isinstance(adapter, Result) else await adapter.generate("Reply with OK.")
    return Availability(
        ok=result.status == "available",
        latencyMs=int((monotonic() - start) * 1000),
        message=result.status,
    )
