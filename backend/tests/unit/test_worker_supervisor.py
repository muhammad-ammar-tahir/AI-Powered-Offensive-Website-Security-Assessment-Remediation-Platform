import uuid
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from docker.errors import NotFound as DockerNotFound
from pydantic import ValidationError

from app.core.config import get_settings
from app.models.enums import ScanStatus
from app.services import worker_supervisor
from app.services.egress_enforcer import FirewallClient, ScopeTarget, job_network_name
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
    malicious_payloads: list[dict[str, object]] = [
        {"job_id": "job-1", "image": "evil/rootkit:latest"},
        {"job_id": "job-1", "user": "root"},
        {"job_id": "job-1", "privileged": True},
        {"job_id": "job-1", "binds": ["/:/host"]},
        {"job_id": "job-1", "read_only": False},
        {"job_id": "job-1", "network_mode": "host"},
        {"job_id": "job-1", "cap_add": ["NET_ADMIN"]},
        {"job_id": "job-1", "capabilities": ["SYS_ADMIN"]},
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
    mock_docker.networks.get.return_value.attrs = {
        "Labels": {
            "scan-platform": "offensive-assessment",
            "scan-job-id": job_id,
        }
    }

    svc = SupervisorService(docker_client=mock_docker, firewall_client=mock_fw)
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
            {"job_id": job_id, "user": "root"},
            {"job_id": job_id, "privileged": True},
        ):
            malicious = await client.post("/containers", json=bad_body, headers=auth_headers)
            assert malicious.status_code == 422

        valid = await client.post(
            "/containers",
            json={"job_id": job_id, "command": ["echo", "ok"]},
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
    mock_docker.networks.get.return_value.attrs = {
        "Labels": {
            "scan-platform": "offensive-assessment",
            "scan-job-id": job_id,
        }
    }

    svc = SupervisorService(docker_client=mock_docker, firewall_client=mock_fw)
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
    res = await worker.spawn(ContainerSpawnRequest(job_id=job_id, command=["true"]))
    assert res["container_id"] == "ctr-client-789"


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
    mock_fw.delete_rules.side_effect = (
        lambda *_args: operations.append("firewall_delete")
    )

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
        "firewall_delete",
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

    mock_fw.delete_rules.assert_not_called()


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
    mock_fw.delete_rules.assert_not_called()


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
    mock_fw.delete_rules.assert_not_called()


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
    mock_fw.delete_rules.assert_not_called()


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

    if network_case == "new_network":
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
    else:
        network.attrs = {"Labels": labels}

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

    svc = SupervisorService(
        docker_client=mock_docker,
        firewall_client=mock_fw,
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
    mock_fw.delete_rules.assert_not_called()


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
    mock_fw.delete_rules.assert_not_called()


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

    mock_fw.delete_rules.assert_awaited_once_with(job_id)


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

    mock_fw.delete_rules.side_effect = [
        RuntimeError("Mock firewall unavailable"),
        {"status": "removed"},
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

    assert mock_fw.delete_rules.await_count == 2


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
    mock_fw.delete_rules.assert_not_called()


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
        mock_fw.delete_rules.assert_not_called()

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
        mock_fw.delete_rules.assert_awaited_once_with(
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

