import subprocess

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

firewall_app = FastAPI(title="Scanner Egress Firewall Service")


class FirewallRuleRequest(BaseModel):
    job_id: str = Field(min_length=1, max_length=128)
    ruleset: str = Field(min_length=1)


def _table_name(job_id: str) -> str:
    safe = "".join(ch for ch in job_id if ch.isalnum())[:16]
    return f"scanner_egress_{safe}"


@firewall_app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@firewall_app.post("/rules", status_code=status.HTTP_201_CREATED)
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


@firewall_app.delete("/rules/{job_id}")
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

