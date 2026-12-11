import re
from typing import Any

import docker
import httpx
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.services.egress_enforcer import (
    EgressEnforcer,
    EgressPolicyError,
    FirewallClient,
    ScopeTarget,
    generate_nftables_ruleset,
    ruleset_sha256,
)

MAX_MEM_BYTES = 512 * 1024 * 1024
MAX_CPUS = 1.0
MAX_PIDS = 100
ALLOWED_NETWORKS = frozenset({"none", "scanner-egress"})


class SupervisorPolicyError(Exception):
    """Raised when a container creation request violates hardened isolation rules."""

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__("; ".join(violations))


def _parse_mem_bytes(raw: str) -> int:
    match = re.fullmatch(r"(\d+)([kKmMgG]?)", raw.strip())
    if not match:
        raise ValueError(f"Invalid memory limit format: {raw}")
    qty = int(match.group(1))
    unit = match.group(2).lower()
    multipliers = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3}
    return qty * multipliers[unit]


class ContainerSpawnRequest(BaseModel):
    image: str = Field(min_length=1, max_length=300)
    command: list[str] = Field(default_factory=list)
    environment: dict[str, str] = Field(default_factory=dict)
    privileged: bool = False
    binds: list[str] = Field(default_factory=list)
    read_only: bool = True
    mem_limit: str = "512m"
    cpus: float = 1.0
    pids_limit: int = 100
    network_mode: str = "none"
    cap_drop: list[str] = Field(default_factory=lambda: ["ALL"])
    cap_add: list[str] = Field(default_factory=list)
    security_opt: list[str] = Field(default_factory=lambda: ["no-new-privileges:true"])
    job_id: str | None = None
    scope: ScopeTarget | None = None


def validate_container_spec(spec: ContainerSpawnRequest) -> list[str]:
    """Return a list of policy violations for a container spawn request."""
    violations: list[str] = []

    if spec.privileged:
        violations.append("privileged containers are forbidden")
    if spec.binds:
        violations.append("host bind mounts are forbidden")
    if not spec.read_only:
        violations.append("read_only root filesystem is required")

    try:
        mem_bytes = _parse_mem_bytes(spec.mem_limit)
        if mem_bytes <= 0 or mem_bytes > MAX_MEM_BYTES:
            violations.append("mem_limit must be > 0 and <= 512m")
    except ValueError as exc:
        violations.append(str(exc))

    if spec.cpus <= 0 or spec.cpus > MAX_CPUS:
        violations.append("cpus must be > 0 and <= 1.0")
    if spec.pids_limit <= 0 or spec.pids_limit > MAX_PIDS:
        violations.append("pids_limit must be between 1 and 100")
    if spec.network_mode not in ALLOWED_NETWORKS:
        violations.append("network_mode must be 'none' or 'scanner-egress'")
    if spec.network_mode == "scanner-egress" and (not spec.job_id or spec.scope is None):
        violations.append("scanner-egress network requires job_id and scope")
    if "ALL" not in [cap.upper() for cap in spec.cap_drop]:
        violations.append("cap_drop must include ALL")
    if spec.cap_add:
        violations.append("cap_add is forbidden")
    if not any(opt.startswith("no-new-privileges") for opt in spec.security_opt):
        violations.append("security_opt must include no-new-privileges")

    return violations


def assert_container_policy(spec: ContainerSpawnRequest) -> None:
    """Enforce container hardening policy or raise SupervisorPolicyError."""
    violations = validate_container_spec(spec)
    if violations:
        raise SupervisorPolicyError(violations)


class SupervisorService:
    """Runs inside the privileged-socket sidecar; enforces policy and egress before Docker SDK."""

    def __init__(
        self,
        docker_client: Any | None = None,
        egress_enforcer: EgressEnforcer | None = None,
        firewall_client: FirewallClient | None = None,
    ) -> None:
        self._docker_client = docker_client
        self._egress_enforcer = egress_enforcer or EgressEnforcer()
        self._firewall_client = firewall_client or FirewallClient()

    def _get_client(self) -> Any:
        if self._docker_client is None:
            self._docker_client = docker.from_env()
        return self._docker_client

    def spawn_container(self, spec: ContainerSpawnRequest) -> dict[str, str]:
        assert_container_policy(spec)
        if spec.network_mode == "scanner-egress":
            raise SupervisorPolicyError(
                ["scanner-egress requires async pre-flight via spawn_with_egress"]
            )
        client = self._get_client()
        container = client.containers.run(
            image=spec.image,
            command=spec.command or None,
            environment=spec.environment or None,
            detach=True,
            privileged=False,
            read_only=True,
            mem_limit=spec.mem_limit,
            nano_cpus=int(spec.cpus * 1_000_000_000),
            pids_limit=spec.pids_limit,
            network_mode=spec.network_mode,
            cap_drop=["ALL"],
            security_opt=spec.security_opt,
        )
        return {"container_id": str(container.id), "status": "created"}

    async def spawn_with_egress(self, spec: ContainerSpawnRequest) -> dict[str, str]:
        assert_container_policy(spec)
        if spec.network_mode == "none":
            return self.spawn_container(spec)

        assert spec.job_id is not None and spec.scope is not None
        allowlist = await self._egress_enforcer.resolve_and_validate(spec.scope)
        ruleset = generate_nftables_ruleset(
            spec.job_id,
            allowlist,
            allow_private=spec.scope.allow_private,
        )
        await self._firewall_client.apply_rules(spec.job_id, ruleset)

        client = self._get_client()
        container = client.containers.run(
            image=spec.image,
            command=spec.command or None,
            environment=spec.environment or None,
            detach=True,
            privileged=False,
            read_only=True,
            mem_limit=spec.mem_limit,
            nano_cpus=int(spec.cpus * 1_000_000_000),
            pids_limit=spec.pids_limit,
            network_mode=spec.network_mode,
            cap_drop=["ALL"],
            security_opt=spec.security_opt,
        )
        return {
            "container_id": str(container.id),
            "status": "created",
            "ruleset_hash": ruleset_sha256(ruleset),
            "ruleset": ruleset,
        }


_supervisor_service = SupervisorService()


def get_supervisor_service() -> SupervisorService:
    return _supervisor_service


supervisor_app = FastAPI(title="Scanner Worker Supervisor")


@supervisor_app.get("/health")
def supervisor_health() -> dict[str, str]:
    return {"status": "ok"}


@supervisor_app.post("/containers", status_code=status.HTTP_201_CREATED)
async def supervisor_spawn_container(
    spec: ContainerSpawnRequest,
) -> dict[str, str]:
    try:
        return await get_supervisor_service().spawn_with_egress(spec)
    except SupervisorPolicyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": "Container policy violation", "violations": exc.violations},
        ) from exc
    except EgressPolicyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": "Egress pre-flight policy violation", "error": str(exc)},
        ) from exc


class ScanWorker:
    """HTTP client used by API/Celery workers to request containers from the supervisor sidecar."""

    def __init__(self, supervisor_url: str | None = None) -> None:
        self._base_url = (supervisor_url or get_settings().SUPERVISOR_URL).rstrip("/")

    async def spawn(self, spec: ContainerSpawnRequest) -> dict[str, str]:
        async with httpx.AsyncClient(base_url=self._base_url, timeout=15.0) as client:
            resp = await client.post("/containers", json=spec.model_dump())
            resp.raise_for_status()
            data: dict[str, str] = resp.json()
            return data
