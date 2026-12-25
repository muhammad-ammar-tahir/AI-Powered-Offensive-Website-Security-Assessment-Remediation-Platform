import uuid
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from docker.errors import NotFound as DockerNotFound
from pydantic import ValidationError

from app.core.config import get_settings
from app.models.enums import ScanStatus
from app.models.scan_job import ScanCleanupTask
from app.services import worker_supervisor
from app.services.egress_enforcer import (
    EgressEnforcer,
    EgressPolicyError,
    FirewallClient,
    ScopeTarget,
    job_bridge_name,
    job_network_name,
)
from app.services.worker_supervisor import (
    DEFAULT_CPU_PERIOD,
    DEFAULT_CPU_QUOTA,
    DEFAULT_MEM_LIMIT,
    DEFAULT_PIDS_LIMIT,
    NON_ROOT_USER,
    ContainerSpawnRequest,
    ScanWorker,
    SupervisorPolicyError,
    SupervisorService,
    supervisor_app,
)


def test_request_schema_forbids_caller_controlled_security_fields() -> None:
    job_id = str(uuid.uuid4())
    malicious_payloads: list[dict[str, object]] = [
        {"job_id": job_id, "image": "evil/rootkit:latest"},
        {"job_id": job_id, "command": ["true"]},
        {"job_id": job_id, "mounts": []},
        {"job_id": job_id, "module": "unknown"},
        {"job_id": job_id, "unknown": None},
        {"job_id": job_id, "user": "root"},
        {"job_id": job_id, "privileged": True},
        {"job_id": job_id, "binds": ["/:/host"]},
        {"job_id": job_id, "read_only": False},
        {"job_id": job_id, "network_mode": "host"},
        {"job_id": job_id, "cap_add": ["NET_ADMIN"]},
        {"job_id": job_id, "capabilities": ["SYS_ADMIN"]},
    ]
    for payload in malicious_payloads:
        with pytest.raises(ValidationError):
            ContainerSpawnRequest.model_validate(payload)


def test_run_container_rejects_unapproved_image_and_enforces_hardening() -> None:
    mock_container = MagicMock()
    mock_container.id = "ctr-hardened-123"
    mock_docker = MagicMock()
    mock_docker.containers.run.return_value = mock_container

    svc = SupervisorService(docker_client=mock_docker)

    with pytest.raises(SupervisorPolicyError, match="ALLOWED_SCANNER_IMAGES"):
        svc._run_container(
            job_id="job-bad",
            image="untrusted/arbitrary:latest",
            network_name="scanner-egress-jobbad",
        )
    mock_docker.containers.run.assert_not_called()

    result = svc._run_container(
        job_id="job-good",
        image="busybox:latest",
        network_name="scanner-egress-jobgood",
        command=["echo", "ok"],
    )
    assert result == {"container_id": "ctr-hardened-123", "status": "created"}
    mock_docker.containers.run.assert_called_once_with(
        image="busybox:latest",
        command=["echo", "ok"],
        environment=None,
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
        network_mode="scanner-egress-jobgood",
        cap_drop=["ALL"],
        security_opt=["no-new-privileges:true"],
        labels={
            "scan-job-id": "job-good",
            "scan-platform": "offensive-assessment",
        },
    )


@pytest.mark.asyncio
async def test_supervisor_http_sidecar_rejects_malicious_and_accepts_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = str(uuid.uuid4())
    mock_container = MagicMock()
    mock_container.id = "ctr-http-456"
    mock_docker = MagicMock()
    mock_docker.containers.run.return_value = mock_container
    mock_fw = AsyncMock(spec=FirewallClient)
    mock_fw.apply_rules.return_value = {"status": "applied"}
    mock_docker.networks.get.return_value.id = "network-id"
    mock_docker.networks.get.return_value.attrs = {
        "Driver": "bridge",
        "Options": {"com.docker.network.bridge.name": job_bridge_name(job_id)},
        "Labels": {
            "scan-platform": "offensive-assessment",
            "scan-job-id": job_id,
        }
    }

    svc = SupervisorService(docker_client=mock_docker, firewall_client=mock_fw)
    monkeypatch.setattr(svc._egress_enforcer, "has_network_coverage", lambda: True)
    svc._egress_enforcer.resolve_and_validate = AsyncMock(  # type: ignore[method-assign]  # Instance-local mock.  # type: ignore[method-assign]
        return_value=MagicMock(
            ips=["93.184.216.34"],
            cidrs=[],
            ports=[443],
            paths=["/"],
            resolved_domains={"example.com": ["93.184.216.34"]},
            pinned_ips={"example.com": "93.184.216.34"},
        )
    )
    svc._load_authoritative_job_and_scope = AsyncMock(  # type: ignore[method-assign]  # Instance-local mock.  # type: ignore[method-assign]
        return_value=(
            ScopeTarget(
                project_url="https://example.com",
                domains=["example.com"],
                ports=[443],
            ),
            "busybox:latest",
        )
    )
    monkeypatch.setattr(worker_supervisor, "get_supervisor_service", lambda: svc)

    auth_headers = {"X-Service-Token": get_settings().SERVICE_AUTH_SECRET}
    transport = httpx.ASGITransport(app=supervisor_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://supervisor") as client:
        for bad_body in (
            {"job_id": job_id, "image": "evil:latest"},
            {"job_id": job_id, "command": ["true"]},
            {"job_id": job_id, "mounts": []},
            {"job_id": job_id, "user": "root"},
            {"job_id": job_id, "privileged": True},
        ):
            malicious = await client.post("/containers", json=bad_body, headers=auth_headers)
            assert malicious.status_code == 422

        unexpected = await client.post(
            "/containers?command=true", json={"job_id": job_id}, headers=auth_headers,
        )
        assert unexpected.status_code == 422
        mock_docker.containers.run.assert_not_called()
        valid = await client.post(
            "/containers",
            json={"job_id": job_id},
            headers=auth_headers,
        )
        assert valid.status_code == 201
        body = valid.json()
        assert body["container_id"] == "ctr-http-456"
        assert body["network"] == job_network_name(job_id)


@pytest.mark.asyncio
async def test_supervisor_rejects_terminal_job_state() -> None:
    job_id = uuid.uuid4()
    fake_job = MagicMock()
    fake_job.status = ScanStatus.COMPLETED
    fake_job.scope_snapshot = {"project_url": "https://example.com", "approved": True}

    fake_result = MagicMock()
    fake_result.scalar_one_or_none.return_value = fake_job
    fake_db = AsyncMock()
    fake_db.execute.return_value = fake_result

    class _Ctx:
        async def __aenter__(self) -> AsyncMock:
            return fake_db

        async def __aexit__(self, *_args: object) -> None:
            return None

    svc = SupervisorService(session_factory=_Ctx)
    with pytest.raises(SupervisorPolicyError, match="cannot spawn container"):
        await svc.spawn_for_job(ContainerSpawnRequest(job_id=str(job_id)))


@pytest.mark.asyncio
async def test_scan_worker_client_calls_supervisor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = str(uuid.uuid4())
    mock_container = MagicMock()
    mock_container.id = "ctr-client-789"
    mock_docker = MagicMock()
    mock_docker.containers.run.return_value = mock_container
    mock_fw = AsyncMock(spec=FirewallClient)
    mock_fw.apply_rules.return_value = {"status": "applied"}
    mock_docker.networks.get.return_value.id = "network-id"
    mock_docker.networks.get.return_value.attrs = {
        "Driver": "bridge",
        "Options": {"com.docker.network.bridge.name": job_bridge_name(job_id)},
        "Labels": {
            "scan-platform": "offensive-assessment",
            "scan-job-id": job_id,
        }
    }

    svc = SupervisorService(docker_client=mock_docker, firewall_client=mock_fw)
    monkeypatch.setattr(svc._egress_enforcer, "has_network_coverage", lambda: True)
    svc._egress_enforcer.resolve_and_validate = AsyncMock(  # type: ignore[method-assign]  # Instance-local mock.  # type: ignore[method-assign]
        return_value=MagicMock(
            ips=["93.184.216.34"],
            cidrs=[],
            ports=[443],
            paths=["/"],
            resolved_domains={"example.com": ["93.184.216.34"]},
            pinned_ips={"example.com": "93.184.216.34"},
        )
    )
    svc._load_authoritative_job_and_scope = AsyncMock(  # type: ignore[method-assign]  # Instance-local mock.  # type: ignore[method-assign]
        return_value=(
            ScopeTarget(
                project_url="https://example.com",
                domains=["example.com"],
                ports=[443],
            ),
            "busybox:latest",
        )
    )
    monkeypatch.setattr(worker_supervisor, "get_supervisor_service", lambda: svc)

    orig_async_client = httpx.AsyncClient

    def _patched_client(*args: object, **kwargs: object) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.ASGITransport(app=supervisor_app)
        return orig_async_client(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "AsyncClient", _patched_client)

    worker = ScanWorker(supervisor_url="http://supervisor:9000")
    res = await worker.spawn(ContainerSpawnRequest(job_id=job_id))
    assert res["container_id"] == "ctr-client-789"


def rule_receipt(job_id: str) -> dict[str, str]:
    return {
        "status": "verified_absent", "job_id": job_id,
        "table": f"scanner_egress_{uuid.UUID(job_id).hex[:16]}",
    }


@pytest.mark.asyncio
async def test_cleanup_removes_resources_before_firewall_rules() -> None:
    job_id = str(uuid.uuid4())
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    container = mock_docker.containers.get.return_value
    container.labels = {
        "scan-platform": "offensive-assessment",
        "scan-job-id": job_id,
    }
    network = mock_docker.networks.get.return_value
    network.attrs = {
        "Labels": {
            "scan-platform": "offensive-assessment",
            "scan-job-id": job_id,
        }
    }
    operations = []

    container.stop.side_effect = (
        lambda **kwargs: operations.append("container_stop")
    )
    container.remove.side_effect = (
        lambda **kwargs: operations.append("container_remove")
    )
    network.remove.side_effect = (
        lambda: operations.append("network_remove")
    )

    def inventory(key: str) -> dict[str, str]:
        operations.append("firewall_inventory")
        return rule_receipt(key)

    mock_fw.verify_absence.side_effect = inventory

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    result = await svc.stop_and_remove_container(
        "mock-container",
        job_id=job_id,
    )

    assert operations == [
        "container_stop",
        "container_remove",
        "network_remove",
        "firewall_inventory",
    ]

    assert result["container"] == "removed"
    assert result["rules"] == "removed"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_stage", ["container", "network"])
async def test_cleanup_preserves_firewall_on_resource_failure(
    failure_stage: str,
) -> None:
    job_id = str(uuid.uuid4())
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    container = mock_docker.containers.get.return_value
    container.labels = {
        "scan-platform": "offensive-assessment",
        "scan-job-id": job_id,
    }
    network = mock_docker.networks.get.return_value
    network.attrs = {
        "Labels": {
            "scan-platform": "offensive-assessment",
            "scan-job-id": job_id,
        }
    }

    if failure_stage == "container":
        container.stop.side_effect = RuntimeError(
            "Mock container removal failure"
        )
    else:
        network.remove.side_effect = RuntimeError(
            "Mock network removal failure"
        )

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    with pytest.raises(RuntimeError, match="Mock"):
        await svc.stop_and_remove_container(
            "mock-container",
            job_id=job_id,
        )

    mock_fw.verify_absence.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "ownership_case",
    ["missing_labels", "wrong_platform", "wrong_job"],
)
async def test_cleanup_rejects_unowned_container(
    ownership_case: str,
) -> None:
    job_id = str(uuid.uuid4())
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    container = mock_docker.containers.get.return_value

    labels = {
        "scan-platform": "offensive-assessment",
        "scan-job-id": job_id,
    }

    if ownership_case == "missing_labels":
        labels = {}
    elif ownership_case == "wrong_platform":
        labels["scan-platform"] = "unrelated-platform"
    elif ownership_case == "wrong_job":
        labels["scan-job-id"] = str(uuid.uuid4())

    container.labels = labels

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    with pytest.raises(
        SupervisorPolicyError,
        match="Container ownership validation failed",
    ):
        await svc.stop_and_remove_container(
            "mock-container",
            job_id=job_id,
        )

    container.stop.assert_not_called()
    container.remove.assert_not_called()
    mock_docker.networks.get.assert_not_called()
    mock_fw.verify_absence.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid_job_id",
    [None, "", "invalid-uuid", "123456"],
)
async def test_cleanup_rejects_invalid_job_identity(
    invalid_job_id: str | None,
) -> None:
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    with pytest.raises(SupervisorPolicyError):
        await svc.stop_and_remove_container(
            "mock-container",
            job_id=invalid_job_id,
        )

    mock_docker.containers.get.assert_not_called()
    mock_docker.networks.get.assert_not_called()
    mock_fw.verify_absence.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "ownership_case",
    ["missing_labels", "wrong_platform", "wrong_job"],
)
async def test_cleanup_rejects_unowned_network(
    ownership_case: str,
) -> None:
    job_id = str(uuid.uuid4())
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    network = mock_docker.networks.get.return_value

    labels = {
        "scan-platform": "offensive-assessment",
        "scan-job-id": job_id,
    }

    if ownership_case == "missing_labels":
        labels = {}
    elif ownership_case == "wrong_platform":
        labels["scan-platform"] = "unrelated-platform"
    elif ownership_case == "wrong_job":
        labels["scan-job-id"] = str(uuid.uuid4())

    network.attrs = {"Labels": labels}

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    with pytest.raises(
        SupervisorPolicyError,
        match="Network ownership validation failed",
    ):
        await svc.stop_and_remove_container(
            job_id=job_id,
        )

    network.remove.assert_not_called()
    mock_fw.verify_absence.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "network_case",
    [
        "new_network",
        "owned_network",
        "missing_labels",
        "wrong_platform",
        "wrong_job",
    ],
)
async def test_spawn_network_ownership_policy(
    network_case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = str(uuid.uuid4())

    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    mock_fw.apply_rules.return_value = {
        "status": "applied",
    }

    mock_docker.containers.run.return_value.id = (
        "mock-container"
    )

    labels = {
        "scan-platform": "offensive-assessment",
        "scan-job-id": job_id,
    }

    network = mock_docker.networks.get.return_value

    network.id = "network-id"
    network.attrs = {
        "Labels": labels,
        "Driver": "bridge",
        "Options": {"com.docker.network.bridge.name": job_bridge_name(job_id)},
    }
    if network_case == "new_network":
        mock_docker.networks.create.return_value = network
        mock_docker.networks.get.side_effect = (
            DockerNotFound(
                "Mock network absent"
            )
        )
    elif network_case == "missing_labels":
        network.attrs = {"Labels": {}}
    elif network_case == "wrong_platform":
        network.attrs = {
            "Labels": {
                **labels,
                "scan-platform": "unrelated-platform",
            }
        }
    elif network_case == "wrong_job":
        network.attrs = {
            "Labels": {
                **labels,
                "scan-job-id": str(uuid.uuid4()),
            }
        }

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    svc._load_authoritative_job_and_scope = AsyncMock(  # type: ignore[method-assign]  # Instance-local mock.
        return_value=(
            ScopeTarget(
                project_url="https://example.com",
                domains=["example.com"],
                ports=[443],
            ),
            "busybox:latest",
        )
    )

    monkeypatch.setattr(svc._egress_enforcer, "has_network_coverage", lambda: True)
    svc._egress_enforcer.resolve_and_validate = AsyncMock(  # type: ignore[method-assign]  # Instance-local mock.
        return_value=MagicMock()
    )

    monkeypatch.setattr(
        worker_supervisor,
        "generate_nftables_ruleset",
        lambda *args, **kwargs: "mock-ruleset",
    )

    spec = ContainerSpawnRequest(job_id=job_id)

    if network_case in {
        "missing_labels",
        "wrong_platform",
        "wrong_job",
    }:
        with pytest.raises(
            SupervisorPolicyError,
            match="Network ownership validation failed",
        ):
            await svc.spawn_for_job(spec)

        mock_fw.apply_rules.assert_not_called()
        mock_docker.containers.run.assert_not_called()
        mock_docker.networks.create.assert_not_called()
        network.remove.assert_not_called()

    else:
        result = await svc.spawn_for_job(spec)

        assert result["container_id"] == "mock-container"

        if network_case == "new_network":
            mock_docker.networks.create.assert_called_once()

            assert (
                mock_docker.networks.create.call_args.kwargs["labels"]
                == labels
            )
        else:
            mock_docker.networks.create.assert_not_called()

        mock_fw.apply_rules.assert_awaited_once()
        mock_docker.containers.run.assert_called_once()
        assert mock_docker.containers.run.call_args.kwargs["network_mode"] == network.id
        assert mock_docker.containers.run.call_args.kwargs["command"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["container", "job"])
@pytest.mark.parametrize(
    "failure_case",
    ["invalid_job", "wrong_owner"],
)
async def test_cleanup_api_rejects_policy_violations(
    endpoint: str,
    failure_case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = str(uuid.uuid4())

    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    container = mock_docker.containers.get.return_value
    container.labels = {
        "scan-platform": "unrelated-platform",
        "scan-job-id": job_id,
    }

    factory = MagicMock()
    db = factory.return_value.__aenter__.return_value
    db.get = AsyncMock(side_effect=[
        ScanCleanupTask(status="pending", container_id="mock-container"),
        MagicMock(status=ScanStatus.FAILED, is_local_fixture=False, container_id="mock-container"),
    ])
    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
        session_factory=factory,
    )

    monkeypatch.setattr(
        worker_supervisor,
        "get_supervisor_service",
        lambda: svc,
    )

    if failure_case == "invalid_job":
        job_id = "invalid-uuid"

    headers = {
        "X-Service-Token": get_settings().SERVICE_AUTH_SECRET,
    }

    transport = httpx.ASGITransport(app=supervisor_app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://supervisor",
    ) as client:
        if endpoint == "container":
            response = await client.delete(
                "/containers/mock-container",
                params={"job_id": job_id},
                headers=headers,
            )
        else:
            response = await client.post(
                f"/jobs/{job_id}/cleanup",
                json={"container_id": "mock-container"},
                headers=headers,
            )

    assert response.status_code == 422

    detail = response.json()["detail"]
    assert detail["message"] == "Cleanup policy violation"
    assert detail["violations"]

    container.stop.assert_not_called()
    container.remove.assert_not_called()
    mock_docker.networks.get.assert_not_called()
    mock_fw.verify_absence.assert_not_called()


@pytest.mark.asyncio
async def test_cleanup_api_requires_job_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    monkeypatch.setattr(
        worker_supervisor,
        "get_supervisor_service",
        lambda: svc,
    )

    transport = httpx.ASGITransport(app=supervisor_app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://supervisor",
    ) as client:
        response = await client.delete(
            "/containers/mock-container",
            headers={
                "X-Service-Token": get_settings().SERVICE_AUTH_SECRET,
            },
        )

    assert response.status_code == 422
    assert (
        response.json()["detail"]["message"]
        == "Cleanup policy violation"
    )

    mock_docker.containers.get.assert_not_called()
    mock_docker.networks.get.assert_not_called()
    mock_fw.verify_absence.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "missing_resource",
    ["container", "network", "both"],
)
async def test_cleanup_handles_already_removed_resources(
    missing_resource: str,
) -> None:
    job_id = str(uuid.uuid4())
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)
    mock_fw.verify_absence.return_value = rule_receipt(job_id)

    labels = {
        "scan-platform": "offensive-assessment",
        "scan-job-id": job_id,
    }

    container = mock_docker.containers.get.return_value
    container.labels = labels

    network = mock_docker.networks.get.return_value
    network.attrs = {"Labels": labels}

    if missing_resource in {"container", "both"}:
        mock_docker.containers.get.side_effect = (
            DockerNotFound(
                "Mock container already removed"
            )
        )

    if missing_resource in {"network", "both"}:
        mock_docker.networks.get.side_effect = (
            DockerNotFound(
                "Mock network already removed"
            )
        )

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    result = await svc.stop_and_remove_container(
        "mock-container",
        job_id=job_id,
    )

    assert result["rules"] == "removed"

    if missing_resource in {"container", "both"}:
        assert result["container"] == "not_found"
        container.stop.assert_not_called()
        container.remove.assert_not_called()
    else:
        assert result["container"] == "removed"
        container.stop.assert_called_once()
        container.remove.assert_called_once()

    if missing_resource in {"network", "both"}:
        network.remove.assert_not_called()
    else:
        network.remove.assert_called_once()

    mock_fw.verify_absence.assert_awaited_once_with(job_id)


@pytest.mark.asyncio
async def test_cleanup_retry_after_firewall_failure() -> None:
    job_id = str(uuid.uuid4())
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    labels = {
        "scan-platform": "offensive-assessment",
        "scan-job-id": job_id,
    }

    container = mock_docker.containers.get.return_value
    container.labels = labels

    network = mock_docker.networks.get.return_value
    network.attrs = {"Labels": labels}

    mock_docker.containers.get.side_effect = [
        container,
        DockerNotFound(
            "Mock container already removed"
        ),
    ]

    mock_docker.networks.get.side_effect = [
        network,
        DockerNotFound(
            "Mock network already removed"
        ),
    ]

    mock_fw.verify_absence.side_effect = [
        RuntimeError("Mock firewall unavailable"),
        rule_receipt(job_id),
    ]

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    with pytest.raises(
        RuntimeError,
        match="Mock firewall unavailable",
    ):
        await svc.stop_and_remove_container(
            "mock-container",
            job_id=job_id,
        )

    result = await svc.stop_and_remove_container(
        "mock-container",
        job_id=job_id,
    )

    assert result["container"] == "not_found"
    assert result["rules"] == "removed"

    container.stop.assert_called_once()
    container.remove.assert_called_once()
    network.remove.assert_called_once()

    assert mock_fw.verify_absence.await_count == 2


@pytest.mark.asyncio
async def test_cleanup_without_container_id_preserves_rules_on_failure() -> None:
    job_id = str(uuid.uuid4())
    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)

    network = mock_docker.networks.get.return_value

    network.attrs = {
        "Labels": {
            "scan-platform": "offensive-assessment",
            "scan-job-id": job_id,
        }
    }

    network.remove.side_effect = RuntimeError(
        "Mock network removal failure"
    )

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    with pytest.raises(
        RuntimeError,
        match="Mock network removal failure",
    ):
        await svc.stop_and_remove_container(
            job_id=job_id,
        )

    mock_docker.containers.get.assert_not_called()
    mock_fw.verify_absence.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario",
    [
        "missing_id",
        "stale_id",
        "no_containers",
        "wrong_owner",
        "discovery_failure",
        "remaining_container",
    ],
)
async def test_job_level_container_discovery(
    scenario: str,
) -> None:
    job_id = str(uuid.uuid4())

    mock_docker = MagicMock()
    mock_fw = AsyncMock(spec=FirewallClient)
    mock_fw.verify_absence.return_value = rule_receipt(job_id)

    labels = {
        "scan-platform": "offensive-assessment",
        "scan-job-id": job_id,
    }

    container = MagicMock()
    container.labels = labels.copy()

    network = mock_docker.networks.get.return_value
    network.attrs = {"Labels": labels.copy()}

    container_id = None

    if scenario == "missing_id":
        mock_docker.containers.list.side_effect = [
            [container],
            [],
        ]

    elif scenario == "stale_id":
        container_id = "stale-container"

        mock_docker.containers.get.side_effect = (
            DockerNotFound(
                "Mock container absent"
            )
        )

        mock_docker.containers.list.side_effect = [
            [container],
            [],
        ]

    elif scenario == "no_containers":
        mock_docker.containers.list.return_value = []

    elif scenario == "wrong_owner":
        container.labels["scan-job-id"] = str(uuid.uuid4())

        mock_docker.containers.list.return_value = [
            container
        ]

    elif scenario == "discovery_failure":
        mock_docker.containers.list.side_effect = (
            RuntimeError("Mock discovery failure")
        )

    elif scenario == "remaining_container":
        mock_docker.containers.list.side_effect = [
            [container],
            [container],
        ]

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
    )

    if scenario in {
        "wrong_owner",
        "discovery_failure",
        "remaining_container",
    }:
        expected_exception = (
            RuntimeError
            if scenario == "discovery_failure"
            else SupervisorPolicyError
        )

        with pytest.raises(expected_exception):
            await svc.stop_and_remove_container(
                container_id,
                job_id=job_id,
            )

        network.remove.assert_not_called()
        mock_fw.verify_absence.assert_not_called()

        if scenario != "remaining_container":
            container.stop.assert_not_called()
            container.remove.assert_not_called()

    else:
        result = await svc.stop_and_remove_container(
            container_id,
            job_id=job_id,
        )

        assert result["rules"] == "removed"

        if scenario in {"missing_id", "stale_id"}:
            assert result["container"] == "removed"

            container.stop.assert_called_once()
            container.remove.assert_called_once()

        else:
            container.stop.assert_not_called()
            container.remove.assert_not_called()

        network.remove.assert_called_once()
        mock_fw.verify_absence.assert_awaited_once_with(
            job_id
        )

        assert mock_docker.containers.list.call_count == 2

    mock_docker.containers.list.assert_any_call(
        all=True,
        filters={
            "label": [
                "scan-platform=offensive-assessment",
                f"scan-job-id={job_id}",
            ]
        },
    )



@pytest.mark.parametrize("field", ["command", "image", "mounts", "privileged", "unknown"])
def test_cleanup_forbids_extra_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        worker_supervisor.JobCleanupRequest.model_validate({field: True})


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "no_networks", "missing_task", "real", "simulation", "override",
    "wrong_bridge", "foreign_created",
    "network_timeout", "firewall_denied", "rollback_owner_changed", "container_timeout",
])
async def test_spawn_isolation_and_partial_creation(
    case: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    job_id = uuid.uuid4()
    spec = ContainerSpawnRequest(job_id=str(job_id))
    job = MagicMock(
        status=ScanStatus.RUNNING,
        execution_mode=case if case in {"real", "simulation"} else "orchestration_test",
        scope_snapshot={"project_url": "https://fixture.invalid", "approved": True},
        config_snapshot={"image": "busybox:latest"} if case == "override" else {},
    )
    task = ScanCleanupTask(job_id=job_id, status="awaiting_terminal")
    factory = MagicMock()
    db = AsyncMock()
    factory.return_value.__aenter__.return_value = db
    db.execute.return_value = MagicMock()
    db.execute.return_value.scalar_one_or_none.return_value = job
    db.get.return_value = None if case == "missing_task" else task

    client = MagicMock()
    network = client.networks.create.return_value
    network.id = "original-id"
    network.attrs = {
        "Labels": {"scan-platform": "offensive-assessment", "scan-job-id": str(job_id)},
        "Driver": "bridge",
        "Options": {"com.docker.network.bridge.name": job_bridge_name(str(job_id))},
    }
    client.networks.get.side_effect = DockerNotFound("absent")
    fw = AsyncMock(spec=FirewallClient)
    fw.apply_rules.return_value = {"status": "applied"}
    if case == "no_networks":
        client.networks = None
    elif case == "wrong_bridge":
        network.attrs["Options"] = {}
    elif case == "foreign_created":
        network.attrs["Labels"] = {}
    elif case == "network_timeout":
        client.networks.create.side_effect = TimeoutError("private fixture detail")
    elif case in {"firewall_denied", "rollback_owner_changed"}:
        fw.apply_rules.return_value = {"status": "denied"}
        if case == "rollback_owner_changed":
            network.reload.side_effect = lambda: network.attrs.update(Labels={})
    elif case == "container_timeout":
        client.containers.run.side_effect = TimeoutError("private fixture detail")

    enforcer = AsyncMock(spec=EgressEnforcer)
    enforcer.has_network_coverage.return_value = True
    svc = SupervisorService(client, enforcer, fw, factory)
    monkeypatch.setattr(svc, "_require_current_scope", AsyncMock())
    monkeypatch.setattr(worker_supervisor, "generate_nftables_ruleset", lambda *a, **kw: "fake")
    with pytest.raises((SupervisorPolicyError, EgressPolicyError)) as error:
        await svc.spawn_for_job(spec)
    assert "private fixture detail" not in caplog.text + str(error.value)
    if case in {"real", "simulation", "override", "missing_task"}:
        enforcer.resolve_and_validate.assert_not_called()
        client.networks.get.assert_not_called()
    if case in {"container_timeout", "network_timeout"}:
        db.get.assert_any_await(ScanCleanupTask, job_id)
        db.get.assert_awaited_with(ScanCleanupTask, job_id, with_for_update=True)
        db.commit.assert_awaited_once_with()
        stage = "network_create" if case == "network_timeout" else "container"
        assert task.last_error == f"Supervisor spawn incomplete at {stage}"
        assert task.status == "awaiting_terminal"
        assert f"job={job_id} stage={stage}" in caplog.text
    if case == "container_timeout":
        client.containers.run.assert_called_once()
        fw.apply_rules.assert_awaited_once()
    else:
        client.containers.run.assert_not_called()
    if case == "firewall_denied":
        network.remove.assert_called_once_with()
    else:
        network.remove.assert_not_called()
    if case == "rollback_owner_changed":
        network.reload.assert_called_once_with()
        client.networks.get.assert_called_once()
    fw.verify_absence.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["pending", "completed"])
async def test_late_spawn_failure_preserves_cleanup(status: str) -> None:
    task = ScanCleanupTask(job_id=uuid.uuid4(), status=status, last_error="existing")
    factory = MagicMock()
    db = AsyncMock()
    factory.return_value.__aenter__.return_value = db
    db.get.return_value = task
    svc = SupervisorService(docker_client=MagicMock(), session_factory=factory)
    await svc._record_incomplete_spawn(str(task.job_id), "container")
    assert (task.status, task.last_error) == (status, "existing")
    db.commit.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["absent", "not_found", "verified_absent", "wrong_table"])
async def test_cleanup_requires_verified_rule_absence(status: str) -> None:
    key = str(uuid.uuid4())
    docker = MagicMock()
    docker.containers.list.return_value = []
    docker.networks.get.side_effect = DockerNotFound("fixture")
    fw = AsyncMock(spec=FirewallClient)
    receipt = rule_receipt(key)
    receipt["status"] = status
    if status == "wrong_table":
        receipt.update(status="verified_absent", table="unrelated")
    fw.verify_absence.return_value = receipt
    service = SupervisorService(docker_client=docker, firewall_client=fw)
    if status == "verified_absent":
        assert await service.stop_and_remove_container(job_id=key) == {
            "container": "not_found", "rules": "removed", "verified_job_id": key,
        }
    else:
        with pytest.raises(SupervisorPolicyError):
            await service.stop_and_remove_container(job_id=key)


@pytest.mark.parametrize("inventory", ["absent", "present", "lookup_failed", "malformed"])
def test_rule_absence_requires_successful_inventory(
    inventory: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib.util
    import json
    from pathlib import Path
    from subprocess import CompletedProcess

    from fastapi import HTTPException

    path = Path(__file__).resolve().parents[3] / "firewall" / "app.py"
    spec = importlib.util.spec_from_file_location("firewall_cleanup", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    key = str(uuid.uuid4())
    name = rule_receipt(key)["table"] if inventory == "present" else "unrelated"
    tables = [{"table": {"family": "inet", "name": name}}]
    data = "{}" if inventory == "malformed" else json.dumps({"nftables": tables})
    runner = MagicMock(side_effect=[
        CompletedProcess([], int(inventory == "lookup_failed"), data, ""),
    ])
    monkeypatch.setattr(module.subprocess, "run", runner)
    if inventory == "absent":
        assert module.verify_absence(key)["status"] == "verified_absent"
    else:
        with pytest.raises(HTTPException) as error:
            module.verify_absence(key)
        assert error.value.status_code == 503
        assert "private" not in error.value.detail
    runner.assert_called_once()
    assert runner.call_args.args[0] == ["nft", "-j", "list", "tables", "inet"]


@pytest.mark.asyncio
async def test_firewall_contract_is_read_only_and_job_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib.util
    import secrets
    from pathlib import Path
    from subprocess import CompletedProcess

    path = Path(__file__).resolve().parents[3] / "firewall" / "app.py"
    spec = importlib.util.spec_from_file_location("firewall_contract", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    token = secrets.token_hex(32)
    monkeypatch.setenv("FIREWALL_AUTH_SECRET", token)
    runner = MagicMock(return_value=CompletedProcess(
        [], 0, '{"nftables":[{"metainfo":{"version":"fixture"}}]}', "",
    ))
    monkeypatch.setattr(module.subprocess, "run", runner)
    transport = httpx.ASGITransport(app=module.firewall_app)
    key = str(uuid.uuid4())
    other = str(uuid.uuid4())
    endpoint = f"/jobs/{key}/rules/absence"
    async with httpx.AsyncClient(transport=transport, base_url="http://fixture") as client:
        headers = {"X-Service-Token": get_settings().SERVICE_AUTH_SECRET}
        response = await client.post(
            "/rules", json={"job_id": key, "ruleset": "fixture private text"}, headers=headers,
        )
        assert response.status_code in (404, 405)
        assert "fixture private text" not in response.text
        assert (await client.get(f"/rules/{key}", headers=headers)).status_code == 404
        assert (await client.delete(f"/rules/{key}", headers=headers)).status_code == 404
        assert (await client.get(endpoint, headers=headers)).status_code == 403
        runner.assert_not_called()
        captured: dict[str, str] = {}

        async def forward(request: httpx.Request) -> httpx.Response:
            captured["X-Service-Token"] = request.headers["X-Service-Token"]
            assert request.method == "GET" and request.url.path == endpoint
            assert not request.content and token not in str(request.headers)
            return await client.get(endpoint, headers=captured)

        original = httpx.AsyncClient
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(
            transport=httpx.MockTransport(forward), **kw,
        ))
        fw = FirewallClient(firewall_url="http://fixture", service_token=token)
        assert (await fw.verify_absence(key))["status"] == "verified_absent"
        assert (await client.get(endpoint.replace(key, other), headers=captured)).status_code == 403
        for invalid in ("invalid", key.replace("-", ""), str(uuid.UUID(int=0))):
            assert (await client.get(
                endpoint.replace(key, invalid), headers=captured,
            )).status_code == 422
        assert (await client.get(endpoint + "?ruleset=bad", headers=captured)).status_code == 422
        assert (await client.request(
            "GET", endpoint, headers=captured, json={"ruleset": "bad"},
        )).status_code == 422
        runner.assert_called_once()
        monkeypatch.delenv("FIREWALL_AUTH_SECRET")
        assert (await client.get(endpoint, headers=captured)).status_code == 503
        with pytest.raises(RuntimeError):
            module._validate_startup_configuration()


@pytest.mark.asyncio
async def test_supervisor_missing_isolation_is_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = MagicMock()
    svc = SupervisorService(docker_client=docker, firewall_client=AsyncMock(spec=FirewallClient))
    monkeypatch.setattr(worker_supervisor, "get_supervisor_service", lambda: svc)
    monkeypatch.setattr(svc._egress_enforcer, "has_network_coverage", lambda: True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=supervisor_app), base_url="http://fixture",
    ) as client:
        assert (await client.get("/ready")).status_code == 401
        response = await client.get(
            "/ready", headers={"X-Service-Token": get_settings().SERVICE_AUTH_SECRET},
        )
        assert response.status_code == 503
        assert response.json() == {"status": "unavailable", "isolation": "unverified"}
    docker.assert_not_called()


@pytest.mark.asyncio
async def test_privileged_clients_refuse_missing_or_shared_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import secrets

    from app.core.config import Settings

    shared = get_settings().SERVICE_AUTH_SECRET
    with pytest.raises(ValidationError):
        Settings(FIREWALL_AUTH_SECRET=shared)
    with pytest.raises(EgressPolicyError):
        FirewallClient(service_token=shared)
    with pytest.raises(SupervisorPolicyError):
        ScanWorker(service_token="")
    transport = MagicMock(side_effect=AssertionError("unexpected network client"))
    monkeypatch.setattr(httpx, "AsyncClient", transport)
    key = str(uuid.uuid4())
    for url, secret in [("", secrets.token_hex(32)), ("http://fixture", "")]:
        client = FirewallClient(firewall_url=url, service_token=secret)
        with pytest.raises(EgressPolicyError):
            await client.verify_absence(key)
        with pytest.raises(EgressPolicyError):
            await client.apply_rules(key)
    transport.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["unknown", "running", "completed_cleanup", "different_container"])
async def test_cleanup_http_requires_matching_terminal_obligation(
    monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    key = uuid.uuid4()
    docker = MagicMock()
    fw = AsyncMock(spec=FirewallClient)
    factory = MagicMock()
    db = factory.return_value.__aenter__.return_value
    task = ScanCleanupTask(
        job_id=key, container_id="owned",
        status="completed" if case == "completed_cleanup" else "pending",
    )
    job = MagicMock(
        id=key, is_local_fixture=False, container_id="owned",
        status=ScanStatus.RUNNING if case == "running" else ScanStatus.FAILED,
    )
    db.get = AsyncMock(side_effect=[None if case == "unknown" else task, job])
    service = SupervisorService(
        session_factory=factory, docker_client=docker, firewall_client=fw,
    )
    monkeypatch.setattr(worker_supervisor, "get_supervisor_service", lambda: service)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=supervisor_app), base_url="http://fixture",
    ) as client:
        response = await client.post(
            f"/jobs/{key}/cleanup",
            json={"container_id": "other" if case == "different_container" else "owned"},
            headers={"X-Service-Token": get_settings().SERVICE_AUTH_SECRET},
        )
        assert response.status_code == 422
    assert not docker.mock_calls and not fw.mock_calls
