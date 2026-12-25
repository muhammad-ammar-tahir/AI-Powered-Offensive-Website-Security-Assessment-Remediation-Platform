import asyncio
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from docker.errors import NotFound as DockerNotFound

from app.services.egress_enforcer import (
    EgressAllowlist,
    EgressEnforcer,
    EgressPolicyError,
    FirewallClient,
    ScopeTarget,
    default_head_requester,
    generate_nftables_ruleset,
    job_bridge_name,
    job_network_name,
)
from app.services.egress_proxy import EgressProxyPolicy, L7EgressProxy
from app.services.worker_supervisor import ContainerSpawnRequest, SupervisorService


def test_per_job_bridge_and_nft_table_isolation() -> None:
    job_a = str(uuid.uuid4())
    job_b = str(uuid.uuid4())

    bridge_a = job_bridge_name(job_a)
    bridge_b = job_bridge_name(job_b)
    assert len(bridge_a) <= 15
    assert len(bridge_b) <= 15
    assert bridge_a != bridge_b
    assert job_network_name(job_a) != job_network_name(job_b)

    allow_a = EgressAllowlist(
        ips=["93.184.216.34"],
        cidrs=[],
        ports=[443],
        paths=["/api"],
        resolved_domains={"a.example.com": ["93.184.216.34"]},
        pinned_ips={"a.example.com": "93.184.216.34"},
    )
    allow_b = EgressAllowlist(
        ips=["198.51.100.10"],
        cidrs=[],
        ports=[8443],
        paths=["/v2"],
        resolved_domains={"b.example.com": ["198.51.100.10"]},
        pinned_ips={"b.example.com": "198.51.100.10"},
    )

    rules_a = generate_nftables_ruleset(job_a, allow_a)
    rules_b = generate_nftables_ruleset(job_b, allow_b)

    assert f'iifname "{bridge_a}"' in rules_a
    assert f'iifname "{bridge_b}"' not in rules_a
    assert "93.184.216.34" in rules_a
    assert "198.51.100.10" not in rules_a

    assert f'iifname "{bridge_b}"' in rules_b
    assert f'iifname "{bridge_a}"' not in rules_b
    assert "198.51.100.10" in rules_b
    assert "93.184.216.34" not in rules_b


@pytest.mark.asyncio
async def test_supervisor_fails_closed_when_firewall_apply_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_docker = MagicMock()
    mock_docker.networks.get.side_effect = DockerNotFound("missing")
    mock_network = MagicMock()
    mock_docker.networks.create.return_value = mock_network

    mock_fw = AsyncMock(spec=FirewallClient)
    mock_fw.apply_rules.side_effect = RuntimeError("nftables service down")

    scope = ScopeTarget(
        project_url="https://target.example.com",
        domains=["target.example.com"],
        ports=[443],
        allow_private=False,
    )
    enforcer = EgressEnforcer(
        resolver=lambda _host: ["93.184.216.34"],
        head_requester=AsyncMock(return_value=(200, None)),
    )
    monkeypatch.setattr(enforcer, "has_network_coverage", lambda: True)
    sessions = MagicMock()
    sessions.return_value.__aenter__.return_value = AsyncMock()
    supervisor = SupervisorService(
        session_factory=sessions,
        docker_client=mock_docker,
        egress_enforcer=enforcer,
        firewall_client=mock_fw,
    )
    supervisor._load_authoritative_job_and_scope = AsyncMock(  # type: ignore[method-assign]
        return_value=(scope, "busybox:latest")
    )

    spec = ContainerSpawnRequest(job_id=str(uuid.uuid4()))
    mock_network.id = "network-id"
    mock_network.attrs = {
        "Labels": {"scan-platform": "offensive-assessment", "scan-job-id": spec.job_id},
        "Driver": "bridge",
        "Options": {"com.docker.network.bridge.name": job_bridge_name(spec.job_id)},
    }
    with pytest.raises(EgressPolicyError, match="Fail-closed"):
        await supervisor.spawn_for_job(spec)

    mock_docker.containers.run.assert_not_called()
    mock_fw.apply_rules.assert_awaited_once()
    mock_network.remove.assert_called_once_with()


@pytest.mark.asyncio
async def test_l7_egress_proxy_enforces_paths_methods_hosts_and_pinned_ip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Only this loopback transport fixture simulates a covered environment.
    monkeypatch.setattr(EgressEnforcer, "has_network_coverage", staticmethod(lambda: True))
    seen_hosts: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            seen_hosts.append(self.headers.get("Host", ""))
            if self.path == "/redirect-evil":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(f"ok:{self.path}".encode())

        def log_message(self, _format: str, *_args: object) -> None:
            return None

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server_port = server.server_address[1]
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    policy = EgressProxyPolicy(
        allowed_hosts=["app.internal.test"],
        pinned_ips={"app.internal.test": "127.0.0.1"},
        allowed_ports=[server_port],
        allowed_paths=["/api/v1", "/redirect-evil"],
        allowed_methods=["GET", "HEAD"],
    )
    proxy = L7EgressProxy(policy, bind_host="127.0.0.1", bind_port=0)
    proxy_port = await proxy.start()

    try:
        async with httpx.AsyncClient(
            proxy=f"http://127.0.0.1:{proxy_port}",
            timeout=5.0,
        ) as client:
            ok_resp = await client.get(f"http://app.internal.test:{server_port}/api/v1/health")
            assert ok_resp.status_code == 200
            assert ok_resp.text == "ok:/api/v1/health"
            assert seen_hosts[-1] == f"app.internal.test:{server_port}"

            bad_path = await client.get(f"http://app.internal.test:{server_port}/admin")
            assert bad_path.status_code == 403

            bad_host = await client.get(f"http://evil.example.com:{server_port}/api/v1/health")
            assert bad_host.status_code == 403

            bad_method = await client.post(f"http://app.internal.test:{server_port}/api/v1/health")
            assert bad_method.status_code == 403

            bad_redir = await client.get(f"http://app.internal.test:{server_port}/redirect-evil")
            assert bad_redir.status_code == 403
    finally:
        await proxy.stop()
        server.shutdown()
        server.server_close()


@pytest.mark.asyncio
async def test_default_head_requester_pins_ip_with_host_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Only this loopback transport fixture simulates a covered environment.
    monkeypatch.setattr(EgressEnforcer, "has_network_coverage", staticmethod(lambda: True))
    seen_hosts: list[str] = []

    class HeadHandler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:  # noqa: N802
            seen_hosts.append(self.headers.get("Host", ""))
            self.send_response(200)
            self.end_headers()

        def log_message(self, _format: str, *_args: object) -> None:
            return None

    server = HTTPServer(("127.0.0.1", 0), HeadHandler)
    port = server.server_address[1]
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # Hostname does not exist in DNS; succeeds only because IP is pinned to 127.0.0.1
        status_code, loc = await asyncio.wait_for(
            default_head_requester(
                f"http://nonexistent-pinned-host.invalid:{port}/",
                pinned_ip="127.0.0.1",
            ),
            timeout=5.0,
        )
        assert status_code == 200
        assert loc is None
        assert seen_hosts == [f"nonexistent-pinned-host.invalid:{port}"]
    finally:
        server.shutdown()
        server.server_close()

