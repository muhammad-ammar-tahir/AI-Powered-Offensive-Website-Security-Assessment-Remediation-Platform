import contextlib
import shutil
import subprocess
import uuid

import docker
import pytest

from app.services.egress_enforcer import (
    EgressAllowlist,
    generate_nftables_ruleset,
    job_bridge_name,
    job_network_name,
)


def _require_docker_and_nft() -> docker.DockerClient:
    if shutil.which("nft") is None:
        pytest.skip("nft binary not installed")
    try:
        client = docker.from_env()
        client.ping()
        return client
    except Exception as exc:
        pytest.skip(f"Docker daemon not accessible in this environment: {exc}")


@pytest.mark.integration
def test_real_docker_egress_isolation_and_concurrent_jobs() -> None:
    """Prove real container egress enforcement, nft table inspection, and per-job isolation."""
    client = _require_docker_and_nft()

    job_a = str(uuid.uuid4())
    job_b = str(uuid.uuid4())
    net_a = None
    net_b = None
    target_a = None
    target_b = None
    scanner_a = None
    scanner_b = None
    table_a = f"scanner_egress_{''.join(c for c in job_a if c.isalnum())[:16]}"
    table_b = f"scanner_egress_{''.join(c for c in job_b if c.isalnum())[:16]}"

    try:
        # Start two isolated target HTTP servers
        target_a = client.containers.run(
            "python:3.14-alpine",
            command=["python", "-m", "http.server", "8080"],
            detach=True,
        )
        target_b = client.containers.run(
            "python:3.14-alpine",
            command=["python", "-m", "http.server", "8080"],
            detach=True,
        )
        target_a.reload()
        target_b.reload()
        ip_a = target_a.attrs["NetworkSettings"]["IPAddress"]
        ip_b = target_b.attrs["NetworkSettings"]["IPAddress"]

        bridge_a = job_bridge_name(job_a)
        bridge_b = job_bridge_name(job_b)
        net_a = client.networks.create(
            job_network_name(job_a),
            driver="bridge",
            options={"com.docker.network.bridge.name": bridge_a},
        )
        net_b = client.networks.create(
            job_network_name(job_b),
            driver="bridge",
            options={"com.docker.network.bridge.name": bridge_b},
        )

        rules_a = generate_nftables_ruleset(
            job_a,
            EgressAllowlist(
                ips=[ip_a],
                cidrs=[],
                ports=[8080],
                paths=["/"],
                resolved_domains={},
            ),
            bridge_name=bridge_a,
            allow_private=True,
        )
        rules_b = generate_nftables_ruleset(
            job_b,
            EgressAllowlist(
                ips=[ip_b],
                cidrs=[],
                ports=[8080],
                paths=["/"],
                resolved_domains={},
            ),
            bridge_name=bridge_b,
            allow_private=True,
        )
        res_a = subprocess.run(["nft", "-f", "-"], input=rules_a, text=True, check=False)
        res_b = subprocess.run(["nft", "-f", "-"], input=rules_b, text=True, check=False)
        assert res_a.returncode == 0
        assert res_b.returncode == 0

        scanner_a = client.containers.run(
            "curlimages/curl:latest",
            command=["sleep", "60"],
            detach=True,
            network_mode=job_network_name(job_a),
        )
        scanner_b = client.containers.run(
            "curlimages/curl:latest",
            command=["sleep", "60"],
            detach=True,
            network_mode=job_network_name(job_b),
        )

        # Allowed target for job A -> 200
        res_ok = scanner_a.exec_run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", f"http://{ip_a}:8080/"])
        assert res_ok.exit_code == 0
        assert res_ok.output.decode().strip() == "200"

        # Disallowed target (target B) from job A -> blocked
        res_blocked = scanner_a.exec_run(["curl", "--connect-timeout", "2", f"http://{ip_b}:8080/"])
        assert res_blocked.exit_code != 0

        # Concurrent job B reaches target B (200) and cannot reach target A
        res_b_ok = scanner_b.exec_run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", f"http://{ip_b}:8080/"])
        assert res_b_ok.exit_code == 0
        assert res_b_ok.output.decode().strip() == "200"
        res_b_blocked = scanner_b.exec_run(["curl", "--connect-timeout", "2", f"http://{ip_a}:8080/"])
        assert res_b_blocked.exit_code != 0

        # Verify nft table shows drop policy/rule
        nft_out = subprocess.run(
            ["nft", "list", "table", "inet", table_a],
            text=True,
            capture_output=True,
            check=True,
        )
        assert "SCANNER_EGRESS_DROP" in nft_out.stdout
    finally:
        for ctr in (scanner_a, scanner_b, target_a, target_b):
            if ctr is not None:
                with contextlib.suppress(Exception):
                    ctr.remove(force=True)
        for tbl in (table_a, table_b):
            with contextlib.suppress(Exception):
                subprocess.run(["nft", "delete", "table", "inet", tbl], check=False)
        for net in (net_a, net_b):
            if net is not None:
                with contextlib.suppress(Exception):
                    net.remove()
