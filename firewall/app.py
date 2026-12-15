import os
import re
import secrets
import subprocess
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

# CR-01 Architecture Justification:
# The firewall service runs with `network_mode: host` on the dedicated scanner host/VM
# (Option a/c). A container in its own network namespace cannot filter traffic traversing
# Docker bridge interfaces (`br-<short_id>`) on the host. Running in the host netns
# with NET_ADMIN allows `nft` inet forward rules to inspect and drop/accept every
# packet leaving each per-job scanner bridge. Supervisor fails closed if apply_rules fails.
def _validate_startup_configuration() -> None:
    secret = os.environ.get("SERVICE_AUTH_SECRET", "")

    if not re.fullmatch(r"[0-9a-f]{64}", secret):
        raise RuntimeError(
            "Firewall requires a securely configured SERVICE_AUTH_SECRET"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    _validate_startup_configuration()
    yield


firewall_app = FastAPI(
    title="Scanner Egress Firewall Service",
    lifespan=lifespan,
)


class FirewallRuleRequest(BaseModel):
    job_id: str = Field(min_length=1, max_length=128)
    ruleset: str = Field(min_length=1)


def _require_service_auth(
    x_service_token: Annotated[str | None, Header(alias="X-Service-Token")] = None,
) -> None:
    if not x_service_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Service-Token",
        )
    expected = os.environ.get("SERVICE_AUTH_SECRET", "")

    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service authentication is not configured securely",
        )

    if (
        not re.fullmatch(r"[0-9a-f]{64}", x_service_token)
        or not secrets.compare_digest(x_service_token, expected)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid service token",
        )


def _table_name(job_id: str) -> str:
    safe = "".join(ch for ch in job_id if ch.isalnum())[:16]
    return f"scanner_egress_{safe}"


@firewall_app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@firewall_app.post(
    "/rules",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_require_service_auth)],
)
def apply_rules(payload: FirewallRuleRequest) -> dict[str, str]:
    """Apply an nftables ruleset for a scan job."""
    proc = subprocess.run(
        ["nft", "-f", "-"],
        input=payload.ruleset,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"nft apply failed: {proc.stderr.strip()}",
        )
    return {"status": "applied", "table": _table_name(payload.job_id)}


@firewall_app.get(
    "/rules/{job_id}",
    dependencies=[Depends(_require_service_auth)],
)
def inspect_rules(job_id: str) -> dict[str, str]:
    """Return the active nftables ruleset for a scan job."""
    table = _table_name(job_id)
    proc = subprocess.run(
        ["nft", "list", "table", "inet", table],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"nft list failed: {proc.stderr.strip()}",
        )
    return {"table": table, "ruleset": proc.stdout}


@firewall_app.delete(
    "/rules/{job_id}",
    dependencies=[Depends(_require_service_auth)],
)
def delete_rules(job_id: str) -> dict[str, str]:
    """Remove the nftables table for a completed/aborted scan job."""
    table = _table_name(job_id)
    proc = subprocess.run(
        ["nft", "delete", "table", "inet", table],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"nft delete failed: {proc.stderr.strip()}",
        )
    return {"status": "deleted", "table": table}
