import contextlib
import uuid

import docker
import pytest

from app.services.egress_enforcer import job_bridge_name, job_network_name
from app.services.worker_supervisor import NON_ROOT_USER, SupervisorService


def _require_docker() -> docker.DockerClient:
    try:
        client = docker.from_env()
        client.ping()
        return client
    except Exception as exc:
        pytest.skip(f"Docker daemon not accessible in this environment: {exc}")


@pytest.mark.integration
def test_worker_supervisor_real_busybox_hardening_and_cleanup() -> None:
    """Start a real BusyBox container via SupervisorService._run_container and verify hardening."""
    client = _require_docker()
    job_id = str(uuid.uuid4())
    net_name = job_network_name(job_id)
    bridge_name = job_bridge_name(job_id)
    net = None
    container_id: str | None = None

    try:
        net = client.networks.create(
            net_name,
            driver="bridge",
            options={"com.docker.network.bridge.name": bridge_name},
        )
        svc = SupervisorService(docker_client=client)
        res = svc._run_container(
            job_id=job_id,
            image="busybox:latest",
            network_name=net_name,
            command=["sleep", "30"],
        )
        container_id = res["container_id"]

        container = client.containers.get(container_id)
        container.reload()
        attrs = container.attrs

        assert attrs["Config"]["User"] == NON_ROOT_USER
        assert attrs["Config"]["Labels"]["scan-job-id"] == job_id
        assert attrs["Config"]["Labels"]["scan-platform"] == "offensive-assessment"
        assert attrs["HostConfig"]["Privileged"] is False
        assert attrs["HostConfig"]["ReadonlyRootfs"] is True
        assert "ALL" in attrs["HostConfig"]["CapDrop"]
        assert "no-new-privileges:true" in attrs["HostConfig"]["SecurityOpt"]
        assert net_name in attrs["NetworkSettings"]["Networks"]
    finally:
        if container_id is not None:
            with contextlib.suppress(Exception):
                client.containers.get(container_id).remove(force=True)
        if net is not None:
            with contextlib.suppress(Exception):
                net.remove()

