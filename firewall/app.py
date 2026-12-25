"""Read-only job checks. A legacy table prefix is not proof of ownership."""

import hmac
import json
import os
import re
import secrets
import subprocess
import uuid
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request


def _validate_startup_configuration() -> str:
    secret = os.environ.get("FIREWALL_AUTH_SECRET", "")
    if not re.fullmatch(r"[0-9a-f]{64}", secret) or secret == os.getenv("SERVICE_AUTH_SECRET"):
        raise RuntimeError("Firewall requires a separate service credential")
    return secret


@asynccontextmanager
async def lifespan(app: FastAPI):
    _validate_startup_configuration()
    yield


firewall_app = FastAPI(
    title="Firewall inventory", lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)


async def _require_service_auth(
    request: Request,
    job_id: str,
    x_service_token: Annotated[str | None, Header(alias="X-Service-Token")] = None,
) -> None:
    if not x_service_token:
        raise HTTPException(401, "Missing service credential")
    try:
        secret = _validate_startup_configuration()
    except RuntimeError:
        raise HTTPException(503, "Service unavailable") from None
    try:
        key = uuid.UUID(job_id)
        if str(key) != job_id or not key.int:
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Invalid job identity") from None
    expected = hmac.digest(bytes.fromhex(secret), b"rules-absence:v1:" + key.bytes, "sha256").hex()
    if (
        len(request.headers.getlist("X-Service-Token")) != 1
        or not re.fullmatch(r"[0-9a-f]{64}", x_service_token)
        or not secrets.compare_digest(expected, x_service_token)
    ):
        raise HTTPException(403, "Invalid service credential")
    if request.query_params or await request.body():
        raise HTTPException(422, "Unexpected parameters")


@firewall_app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@firewall_app.get("/jobs/{job_id}/rules/absence", dependencies=[Depends(_require_service_auth)])
def verify_absence(job_id: str) -> dict[str, str]:
    """Confirm absence only. Never mutate a table or disclose inventory."""
    table = f"scanner_egress_{uuid.UUID(job_id).hex[:16]}"
    try:
        inventory = subprocess.run(
            ["nft", "-j", "list", "tables", "inet"],
            text=True, capture_output=True, check=False, timeout=4,
        )
        entries = json.loads(inventory.stdout)["nftables"]
        if inventory.returncode or not isinstance(entries, list) or not entries:
            raise ValueError
        for entry in entries:
            if set(entry) == {"metainfo"} and isinstance(entry["metainfo"], dict):
                continue
            item = entry["table"]
            if (
                item["family"] != "inet" or not isinstance(item["name"], str)
                or not item["name"] or item["name"] == table
            ):
                raise ValueError
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError):
        raise HTTPException(503, "Rule absence could not be verified") from None
    return {"status": "verified_absent", "table": table, "job_id": job_id}
