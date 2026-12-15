import contextlib
import secrets
import uuid
from typing import Annotated, Any

import docker
import httpx
from docker.errors import NotFound as DockerNotFound
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.models import ScanJob
from app.models.enums import ScanStatus
from app.services.egress_enforcer import (
    EgressEnforcer,
    EgressPolicyError,
    FirewallClient,
    ScopeTarget,
    generate_nftables_ruleset,
    job_bridge_name,
    job_network_name,
    ruleset_sha256,
)

DEFAULT_MEM_LIMIT = "512m"
DEFAULT_CPU_QUOTA = 100_000
DEFAULT_CPU_PERIOD = 100_000
DEFAULT_PIDS_LIMIT = 100
NON_ROOT_USER = "10001:10001"
ALLOWED_JOB_STATES = frozenset({ScanStatus.QUEUED, ScanStatus.RUNNING})


class SupervisorPolicyError(Exception):
    """Raised when a container spawn request violates server-controlled hardening policy."""

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__("; ".join(violations))


class ContainerSpawnRequest(BaseModel):
    """Caller request contains ONLY job_id and non-authoritative hints.

    Security-sensitive fields (image, user, privileged, cap_add, network_mode, binds)
    are forbidden from the request schema and controlled solely by the supervisor.
    """

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1, max_length=128)
    command: list[str] = Field(default_factory=list)
    module: str | None = Field(default=None, max_length=64)


def _require_service_auth(
    x_service_token: Annotated[str | None, Header(alias="X-Service-Token")] = None,
) -> None:
    if not x_service_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Service-Token",
        )
    expected = get_settings().SERVICE_AUTH_SECRET
    if (
        len(x_service_token) != 64
        or not x_service_token.isascii()
        or not secrets.compare_digest(x_service_token, expected)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid service token",
        )


class SupervisorService:
    """Runs inside the privileged-socket sidecar; enforces server-controlled container policy."""

    def __init__(
        self,
        docker_client: Any | None = None,
        egress_enforcer: EgressEnforcer | None = None,
        firewall_client: FirewallClient | None = None,
        session_factory: Any | None = None,
    ) -> None:
        self._docker_client = docker_client
        self._egress_enforcer = egress_enforcer or EgressEnforcer()
        self._firewall_client = firewall_client or FirewallClient()
        self._session_factory = session_factory or AsyncSessionLocal

    def _get_client(self) -> Any:
        if self._docker_client is None:
            self._docker_client = docker.from_env()
        return self._docker_client

    async def _load_authoritative_job_and_scope(self, job_id: str) -> tuple[ScopeTarget, str]:
        try:
            parsed_job_id = uuid.UUID(job_id)
        except ValueError as exc:
            raise EgressPolicyError(f"Invalid job_id: {job_id}") from exc

        settings = get_settings()
        async with self._session_factory() as db:
            job = (
                await db.execute(select(ScanJob).where(ScanJob.id == parsed_job_id))
            ).scalar_one_or_none()
            if job is None:
                raise EgressPolicyError(f"ScanJob {job_id} not found")
            if job.status not in ALLOWED_JOB_STATES:
                raise SupervisorPolicyError(
                    [f"ScanJob {job_id} is in state '{job.status.value}', cannot spawn container"]
                )
            snapshot = job.scope_snapshot
            if not snapshot or not snapshot.get("approved"):
                raise EgressPolicyError(
                    f"ScanJob {job_id} lacks an approved scope_snapshot"
                )
            config_snapshot = job.config_snapshot or {}
            image = str(config_snapshot.get("image") or settings.DEFAULT_SCANNER_IMAGE)
            if image not in settings.allowed_scanner_images_set:
                raise SupervisorPolicyError(
                    [f"Scanner image '{image}' is not in ALLOWED_SCANNER_IMAGES"]
                )
            return ScopeTarget.model_validate(snapshot), image

    def _run_container(
        self,
        *,
        job_id: str,
        image: str,
        network_name: str,
        command: list[str] | None = None,
        environment: dict[str, str] | None = None,
    ) -> dict[str, str]:
        """Single hardened container runner with server-controlled security policy."""
        settings = get_settings()
        if image not in settings.allowed_scanner_images_set:
            raise SupervisorPolicyError(
                [f"Scanner image '{image}' is not in ALLOWED_SCANNER_IMAGES"]
            )

        client = self._get_client()
        container = client.containers.run(
            image=image,
            command=command or None,
            environment=environment or None,
            detach=True,
            user=NON_ROOT_USER,
            privileged=False,
            read_only=True,
            tmpfs={
                "/tmp": "rw,noexec,nosuid,size=64m",
                "/var/run/scan-output": "rw,noexec,nosuid,size=128m",
            },
            mem_limit=DEFAULT_MEM_LIMIT,
            cpu_quota=DEFAULT_CPU_QUOTA,
            cpu_period=DEFAULT_CPU_PERIOD,
            pids_limit=DEFAULT_PIDS_LIMIT,
            network_mode=network_name,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            labels={
                "scan-job-id": job_id,
                "scan-platform": "offensive-assessment",
            },
        )
        return {"container_id": str(container.id), "status": "created"}

    @staticmethod
    def _validate_network_ownership(network: Any, job_id: str) -> None:
        labels = network.attrs.get("Labels") or {}

        if (
            labels.get("scan-platform") != "offensive-assessment"
            or labels.get("scan-job-id") != job_id
        ):
            raise SupervisorPolicyError(
                ["Network ownership validation failed"]
            )

    async def spawn_for_job(self, spec: ContainerSpawnRequest) -> dict[str, str]:
        """Validate job + scope from DB, apply egress rules, and launch hardened container."""
        scope, image = await self._load_authoritative_job_and_scope(spec.job_id)
        allowlist = await self._egress_enforcer.resolve_and_validate(scope)
        bridge_name = job_bridge_name(spec.job_id)
        network_name = job_network_name(spec.job_id)
        ruleset = generate_nftables_ruleset(
            spec.job_id,
            allowlist,
            bridge_name=bridge_name,
            allow_private=scope.allow_private,
        )

        client = self._get_client()
        created_network = False
        if hasattr(client, "networks"):
            try:
                network = client.networks.get(network_name)
                self._validate_network_ownership(
                    network, spec.job_id
                )
            except DockerNotFound:
                client.networks.create(
                    network_name,
                    driver="bridge",
                    options={"com.docker.network.bridge.name": bridge_name},
                    labels={
                        "scan-platform": "offensive-assessment",
                        "scan-job-id": spec.job_id,
                    },
                )
                created_network = True

        # Fail closed: if firewall rules cannot be applied, abort before launching container
        try:
            await self._firewall_client.apply_rules(spec.job_id, ruleset)
        except Exception as exc:
            if created_network and hasattr(client, "networks"):
                with contextlib.suppress(Exception):
                    client.networks.get(network_name).remove()
            raise EgressPolicyError(
                f"Fail-closed: firewall rules could not be applied: {exc}"
            ) from exc

        run_result = self._run_container(
            job_id=spec.job_id,
            image=image,
            network_name=network_name,
            command=spec.command or None,
        )
        return {
            **run_result,
            "network": network_name,
            "bridge": bridge_name,
            "ruleset_hash": ruleset_sha256(ruleset),
            "ruleset": ruleset,
        }

    def _discover_job_containers(
        self, client: Any, job_id: str
    ) -> list[Any]:
        containers = list(
            client.containers.list(
                all=True,
                filters={
                    "label": [
                        "scan-platform=offensive-assessment",
                        f"scan-job-id={job_id}",
                    ]
                },
            )
        )

        for container in containers:
            labels = container.labels or {}

            if (
                labels.get("scan-platform") != "offensive-assessment"
                or labels.get("scan-job-id") != job_id
            ):
                raise SupervisorPolicyError(
                    ["Discovered container ownership validation failed"]
                )

        return containers

    async def stop_and_remove_container(
        self,
        container_id: str | None = None,
        *,
        job_id: str | None = None,
    ) -> dict[str, str]:
        """Stop/remove scanner container, delete firewall rules, and remove per-job network."""
        if not job_id:
            raise SupervisorPolicyError(
                ["Cleanup requires a valid job_id"]
            )

        try:
            parsed_job_id = uuid.UUID(job_id)
        except ValueError as exc:
            raise SupervisorPolicyError(
                ["Cleanup requires a valid job UUID"]
            ) from exc

        if str(parsed_job_id) != job_id:
            raise SupervisorPolicyError(
                ["Cleanup requires a canonical job UUID"]
            )

        container_status = "none"
        client = self._get_client()
        if container_id:
            try:
                container = client.containers.get(container_id)
                labels = container.labels or {}

                if (
                    labels.get("scan-platform") != "offensive-assessment"
                    or labels.get("scan-job-id") != job_id
                ):
                    raise SupervisorPolicyError(
                        ["Container ownership validation failed"]
                    )

                container.stop(timeout=5)
                container.remove(force=True)
                container_status = "removed"
            except DockerNotFound:
                container_status = "not_found"

        discovered = self._discover_job_containers(
            client, job_id
        )

        for container in discovered:
            try:
                container.stop(timeout=5)
                container.remove(force=True)
                container_status = "removed"
            except DockerNotFound:
                continue

        remaining = self._discover_job_containers(
            client, job_id
        )

        if remaining:
            raise SupervisorPolicyError(
                ["Container absence could not be verified"]
            )

        rules_status = "none"
        if job_id:
            # Preserve firewall restrictions until the job network
            # has been successfully removed or is already absent.
            try:
                net = client.networks.get(job_network_name(job_id))
                self._validate_network_ownership(net, job_id)
                net.remove()
            except DockerNotFound:
                pass

            await self._firewall_client.delete_rules(job_id)
            rules_status = "removed"

        return {"container": container_status, "rules": rules_status}


_supervisor_service = SupervisorService()


def get_supervisor_service() -> SupervisorService:
    return _supervisor_service


supervisor_app = FastAPI(title="Scanner Worker Supervisor")


@supervisor_app.get("/health")
def supervisor_health() -> dict[str, str]:
    return {"status": "ok"}


@supervisor_app.post(
    "/containers",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_require_service_auth)],
)
async def supervisor_spawn_container(
    spec: ContainerSpawnRequest,
) -> dict[str, str]:
    try:
        return await get_supervisor_service().spawn_for_job(spec)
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


async def _cleanup_or_reject(
    container_id: str | None,
    job_id: str | None,
) -> dict[str, str]:
    """Translate cleanup policy violations into controlled API errors."""
    try:
        return await get_supervisor_service().stop_and_remove_container(
            container_id,
            job_id=job_id,
        )
    except SupervisorPolicyError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Cleanup policy violation",
                "violations": exc.violations,
            },
        ) from exc


class JobCleanupRequest(BaseModel):
    container_id: str | None = None


@supervisor_app.delete(
    "/containers/{container_id}",
    dependencies=[Depends(_require_service_auth)],
)
async def supervisor_stop_container(
    container_id: str,
    job_id: str | None = None,
) -> dict[str, str]:
    return await _cleanup_or_reject(
        container_id,
        job_id,
    )


@supervisor_app.post(
    "/jobs/{job_id}/cleanup",
    dependencies=[Depends(_require_service_auth)],
)
async def supervisor_cleanup_job(
    job_id: str,
    body: JobCleanupRequest | None = None,
) -> dict[str, str]:
    return await _cleanup_or_reject(
        body.container_id if body else None,
        job_id,
    )


class ScanWorker:
    """HTTP client used by API/Celery workers to request containers from the supervisor sidecar."""

    def __init__(
        self,
        supervisor_url: str | None = None,
        service_token: str | None = None,
    ) -> None:
        settings = get_settings()
        self._base_url = (supervisor_url or settings.SUPERVISOR_URL).rstrip("/")
        self._service_token = service_token or settings.SERVICE_AUTH_SECRET

    async def spawn(self, spec: ContainerSpawnRequest) -> dict[str, str]:
        async with httpx.AsyncClient(base_url=self._base_url, timeout=15.0) as client:
            resp = await client.post(
                "/containers",
                json=spec.model_dump(),
                headers={"X-Service-Token": self._service_token},
            )
            resp.raise_for_status()
            data: dict[str, str] = resp.json()
            return data

    async def cleanup_job(
        self,
        job_id: str,
        *,
        container_id: str | None = None,
    ) -> dict[str, str]:
        async with httpx.AsyncClient(base_url=self._base_url, timeout=15.0) as client:
            resp = await client.post(
                f"/jobs/{job_id}/cleanup",
                json={"container_id": container_id},
                headers={"X-Service-Token": self._service_token},
            )
            resp.raise_for_status()
            data: dict[str, str] = resp.json()
            return data
