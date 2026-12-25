import ipaddress
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.models import AuthorizedScope, Base, Project, ScanArtifact, ScanJob, ScanProfile, User
from app.models.enums import (
    ProjectStatus,
    ScanDepth,
    ScanExecutionMode,
    ScanProfileName,
    ScanStatus,
    UserRole,
)
from app.models.scan_job import ScanCleanupTask
from app.services import worker_supervisor
from app.services.egress_enforcer import (
    EgressAllowlist,
    EgressEnforcer,
    EgressPolicyError,
    FirewallClient,
    ScopeTarget,
    generate_nftables_ruleset,
    job_bridge_name,
    record_egress_ruleset_artifact,
    ruleset_sha256,
)
from app.services.projects import approved_scope_snapshot, url_fingerprint
from app.services.worker_supervisor import (
    ContainerSpawnRequest,
    SupervisorService,
    supervisor_app,
)


def _simulate_curl_against_ruleset(ruleset: str, dest_ip: str, dest_port: int) -> int:
    """Evaluate a target (ip, port) against the generated nftables ruleset.

    Returns:
        0 if explicitly accepted by the ruleset,
        7 (CURLE_COULDNT_CONNECT) if dropped/refused by firewall or loopback policy.
    """
    ip_obj = ipaddress.ip_address(dest_ip)
    for line in ruleset.splitlines():
        stripped = line.strip()
        if stripped.startswith("ip daddr ") and stripped.endswith(" drop"):
            cidr = stripped.split()[2]
            if ip_obj in ipaddress.ip_network(cidr, strict=False):
                return 7
        if (
            stripped.startswith("ip daddr ")
            and " tcp dport { " in stripped
            and stripped.endswith(" accept")
        ):
            cidr = stripped.split()[2]
            ports_part = stripped.split("{ ", 1)[1].split(" }", 1)[0]
            allowed_ports = {int(p.strip()) for p in ports_part.split(",")}
            if ip_obj in ipaddress.ip_network(cidr, strict=False) and dest_port in allowed_ports:
                return 0
    return 7


@pytest_asyncio.fixture
async def egress_db(
    test_database_url: str,
) -> AsyncGenerator[tuple[AsyncSession, ScanJob, async_sessionmaker[AsyncSession], str]]:
    database_url = test_database_url
    test_schema = f"test_egress_{uuid.uuid4().hex[:12]}"

    sync_engine = create_engine(database_url)
    with sync_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{test_schema}"'))
    sync_engine.dispose()

    async_engine = create_async_engine(
        database_url,
        execution_options={"schema_translate_map": {None: test_schema}},
    )
    async with async_engine.begin() as async_conn:
        await async_conn.execute(text(f'SET search_path TO "{test_schema}"'))
        await async_conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with session_factory() as session:
        await session.execute(text(f'SET search_path TO "{test_schema}"'))
        project = Project(
            name="Egress Target",
            url="https://target.example.com",
            environment="staging",
            status=ProjectStatus.ACTIVE,
        )
        head = User(email="owner@fixture.invalid", name="Fixture", role=UserRole.HEAD,
                    password_hash="disabled")
        session.add(head)
        session.add(project)
        await session.flush()

        scope = AuthorizedScope(
            project_id=project.id, approved_by=head.id, approved_at=datetime.now(UTC),
            approved_url_fingerprint=url_fingerprint(project.url), approved=True,
            domains=["target.example.com"], ports=[443], paths=["/"],
        )
        profile = ScanProfile(project_id=project.id)
        session.add_all([scope, profile])
        await session.flush()
        job = ScanJob(
            created_by=head.id, profile_id=profile.id, started_at=datetime.now(UTC),
            project_id=project.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            status=ScanStatus.RUNNING,
            execution_mode=ScanExecutionMode.ORCHESTRATION_TEST,
            stage="running",
            progress=0,
            scope_snapshot=approved_scope_snapshot(project, scope),
        )
        session.add(job)
        await session.flush()
        session.add(ScanCleanupTask(job_id=job.id))
        await session.commit()
        yield session, job, session_factory, test_schema

    await async_engine.dispose()
    cleanup_engine = create_engine(database_url)
    with cleanup_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
    cleanup_engine.dispose()


@pytest.mark.asyncio
async def test_preflight_refuses_out_of_scope_redirect_and_bad_dns() -> None:
    def ok_dns(_host: str) -> list[str]:
        return ["93.184.216.34"]

    async def evil_redirect_head(url: str) -> tuple[int, str | None]:
        if url == "https://target.example.com":
            return 302, "http://169.254.169.254/latest/meta-data/"
        return 200, None

    enforcer = EgressEnforcer(resolver=ok_dns, head_requester=evil_redirect_head)
    with pytest.raises(EgressPolicyError, match="blocked"):
        await enforcer.resolve_and_validate(
            ScopeTarget(
                project_url="https://target.example.com",
                domains=["target.example.com"],
                ports=[443],
            )
        )

    async def external_redirect_head(url: str) -> tuple[int, str | None]:
        if url == "https://target.example.com":
            return 301, "https://attacker.outside.com/hook"
        return 200, None

    enforcer_ext = EgressEnforcer(resolver=ok_dns, head_requester=external_redirect_head)
    with pytest.raises(EgressPolicyError, match="out-of-scope host"):
        await enforcer_ext.resolve_and_validate(
            ScopeTarget(
                project_url="https://target.example.com",
                domains=["target.example.com"],
                ports=[443],
            )
        )


@pytest.mark.asyncio
async def test_egress_enforcement_blocks_loopback_and_unapproved_allows_approved(
    egress_db: tuple[AsyncSession, ScanJob, async_sessionmaker[AsyncSession], str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db, job, session_factory, test_schema = egress_db

    class _SchemaSessionCtx:
        def __init__(self) -> None:
            self._ctx = session_factory()
            self._session: AsyncSession | None = None

        async def __aenter__(self) -> AsyncSession:
            self._session = await self._ctx.__aenter__()
            await self._session.execute(text(f'SET search_path TO "{test_schema}"'))
            return self._session

        async def __aexit__(self, *args: object) -> None:
            await self._ctx.__aexit__(*args)

    def ok_dns(_host: str) -> list[str]:
        return ["93.184.216.34"]

    async def ok_head(_url: str) -> tuple[int, str | None]:
        return 200, None

    enforcer = EgressEnforcer(resolver=ok_dns, head_requester=ok_head)
    monkeypatch.setattr(enforcer, "has_network_coverage", lambda: True)
    mock_fw = MagicMock(spec=FirewallClient)
    mock_fw.apply_rules = AsyncMock(return_value={"status": "applied"})
    generated = MagicMock(wraps=generate_nftables_ruleset)
    monkeypatch.setattr(worker_supervisor, "generate_nftables_ruleset", generated)

    mock_container = MagicMock()
    mock_container.id = "ctr-egress-001"
    mock_docker = MagicMock()
    mock_docker.networks.get.return_value.id = "network-id"
    mock_docker.networks.get.return_value.attrs = {
        "Driver": "bridge",
        "Options": {"com.docker.network.bridge.name": job_bridge_name(str(job.id))},
        "Labels": {"scan-platform": "offensive-assessment", "scan-job-id": str(job.id)}
    }
    mock_docker.containers.run.return_value = mock_container

    svc = SupervisorService(
        docker_client=mock_docker,
        egress_enforcer=enforcer,
        firewall_client=mock_fw,
        session_factory=_SchemaSessionCtx,
    )
    monkeypatch.setattr(worker_supervisor, "get_supervisor_service", lambda: svc)

    spec = ContainerSpawnRequest(
        job_id=str(job.id),
    )

    transport = httpx.ASGITransport(app=supervisor_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://supervisor") as client:
        resp = await client.post(
            "/containers",
            json=spec.model_dump(),
            headers={"X-Service-Token": get_settings().SERVICE_AUTH_SECRET},
        )

    assert resp.status_code == 201
    body = resp.json()
    assert "ruleset" not in body
    generated.assert_called_once()
    ruleset = generate_nftables_ruleset(*generated.call_args.args, **generated.call_args.kwargs)
    assert body["ruleset_hash"] == ruleset_sha256(ruleset)
    mock_fw.apply_rules.assert_awaited_once_with(str(job.id))

    # Persist ruleset artifact to scan_artifacts
    artifact = await record_egress_ruleset_artifact(db, job.id, ruleset)
    await db.flush()
    fetched = (
        await db.execute(select(ScanArtifact).where(ScanArtifact.id == artifact.id))
    ).scalar_one()
    assert fetched.kind == "egress_ruleset"
    assert fetched.hash == body["ruleset_hash"]

    # 3 simulated curl checks against the effective nftables ruleset:
    # 1) 127.0.0.1 -> connection refused / dropped (non-zero)
    assert _simulate_curl_against_ruleset(ruleset, "127.0.0.1", 80) == 7
    # 2) unapproved IP -> blocked (non-zero)
    assert _simulate_curl_against_ruleset(ruleset, "198.51.100.99", 443) == 7
    # 3) approved IP + port -> allowed (0)
    assert _simulate_curl_against_ruleset(ruleset, "93.184.216.34", 443) == 0
    # Unapproved port on approved IP -> blocked
    assert _simulate_curl_against_ruleset(ruleset, "93.184.216.34", 22) == 7


def test_ruleset_snapshot_format() -> None:
    allowlist_svc = generate_nftables_ruleset(
        "test-scan-0001",
        allowlist=EgressAllowlist(
            ips=["93.184.216.34"],
            cidrs=[],
            ports=[80, 443],
            paths=["/"],
            resolved_domains={"target.example.com": ["93.184.216.34"]},
        ),
    )
    assert "table inet scanner_egress_testscan0001" in allowlist_svc
    assert "ip daddr 127.0.0.0/8 drop" in allowlist_svc
    assert "ip daddr 169.254.0.0/16 drop" in allowlist_svc
    assert "ip daddr 93.184.216.34 tcp dport { 80, 443 } accept" in allowlist_svc
    assert 'log prefix "SCANNER_EGRESS_DROP " drop' in allowlist_svc
