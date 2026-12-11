from unittest.mock import MagicMock

import httpx
import pytest

from app.services import worker_supervisor
from app.services.worker_supervisor import (
    ContainerSpawnRequest,
    ScanWorker,
    SupervisorPolicyError,
    SupervisorService,
    supervisor_app,
)


def test_supervisor_rejects_privileged_and_policy_violations() -> None:
    mock_docker = MagicMock()
    svc = SupervisorService(docker_client=mock_docker)

    bad_specs = [
        ContainerSpawnRequest(image="busybox:latest", privileged=True),
        ContainerSpawnRequest(image="busybox:latest", binds=["/:/host"]),
        ContainerSpawnRequest(image="busybox:latest", read_only=False),
        ContainerSpawnRequest(image="busybox:latest", mem_limit="1g"),
        ContainerSpawnRequest(image="busybox:latest", cpus=2.0),
        ContainerSpawnRequest(image="busybox:latest", pids_limit=250),
        ContainerSpawnRequest(image="busybox:latest", network_mode="host"),
        ContainerSpawnRequest(image="busybox:latest", cap_drop=[]),
        ContainerSpawnRequest(image="busybox:latest", cap_add=["NET_ADMIN"]),
        ContainerSpawnRequest(image="busybox:latest", security_opt=[]),
    ]

    for spec in bad_specs:
        with pytest.raises(SupervisorPolicyError):
            svc.spawn_container(spec)

    mock_docker.containers.run.assert_not_called()


def test_supervisor_accepts_hardened_busybox_container() -> None:
    mock_container = MagicMock()
    mock_container.id = "ctr-busybox-123"
    mock_docker = MagicMock()
    mock_docker.containers.run.return_value = mock_container

    svc = SupervisorService(docker_client=mock_docker)
    spec = ContainerSpawnRequest(
        image="busybox:latest",
        command=["echo", "ok"],
    )
    result = svc.spawn_container(spec)

    assert result == {"container_id": "ctr-busybox-123", "status": "created"}
    mock_docker.containers.run.assert_called_once_with(
        image="busybox:latest",
        command=["echo", "ok"],
        environment=None,
        detach=True,
        privileged=False,
        read_only=True,
        mem_limit="512m",
        nano_cpus=1_000_000_000,
        pids_limit=100,
        network_mode="none",
        cap_drop=["ALL"],
        security_opt=["no-new-privileges:true"],
    )


@pytest.mark.asyncio
async def test_supervisor_http_sidecar_rejects_malicious_and_accepts_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_container = MagicMock()
    mock_container.id = "ctr-http-456"
    mock_docker = MagicMock()
    mock_docker.containers.run.return_value = mock_container

    svc = SupervisorService(docker_client=mock_docker)
    monkeypatch.setattr(worker_supervisor, "get_supervisor_service", lambda: svc)

    transport = httpx.ASGITransport(app=supervisor_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://supervisor") as client:
        malicious = await client.post(
            "/containers",
            json={"image": "busybox:latest", "privileged": True, "binds": ["/:/mnt"]},
        )
        assert malicious.status_code == 422
        violations = malicious.json()["detail"]["violations"]
        assert "privileged containers are forbidden" in violations
        assert "host bind mounts are forbidden" in violations

        valid = await client.post(
            "/containers",
            json={"image": "busybox:latest", "command": ["echo", "ok"]},
        )
        assert valid.status_code == 201
        assert valid.json() == {"container_id": "ctr-http-456", "status": "created"}


@pytest.mark.asyncio
async def test_scan_worker_client_calls_supervisor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_container = MagicMock()
    mock_container.id = "ctr-client-789"
    mock_docker = MagicMock()
    mock_docker.containers.run.return_value = mock_container

    svc = SupervisorService(docker_client=mock_docker)
    monkeypatch.setattr(worker_supervisor, "get_supervisor_service", lambda: svc)

    # Route ScanWorker's httpx client to supervisor_app via ASGITransport
    orig_async_client = httpx.AsyncClient

    def _patched_client(*args: object, **kwargs: object) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.ASGITransport(app=supervisor_app)
        return orig_async_client(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "AsyncClient", _patched_client)

    worker = ScanWorker(supervisor_url="http://supervisor:9000")
    res = await worker.spawn(ContainerSpawnRequest(image="busybox:latest", command=["true"]))
    assert res["container_id"] == "ctr-client-789"
