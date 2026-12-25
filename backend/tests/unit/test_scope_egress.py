"""Offline decisions only. No proxy server, HTTP transport or system resolution."""

import asyncio
import socket
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, Mock

import httpx
import pytest

from app.models import AuthorizedScope, Project, ScanJob, ScanProfile, User
from app.models.enums import ProjectStatus, ScanExecutionMode, ScanStatus, UserRole
from app.models.scan_job import ScanCleanupTask
from app.repositories.projects import ProjectRepository
from app.security.scope_policy import default_dns_resolver
from app.services.egress_enforcer import (
    EgressEnforcer,
    EgressPolicyError,
    ScopeTarget,
    default_head_requester,
)
from app.services.egress_proxy import EgressProxyPolicy, L7EgressProxy
from app.services.projects import approved_scope_snapshot, url_fingerprint
from app.services.scope_validation import ScopeValidationService
from app.services.worker_supervisor import ContainerSpawnRequest, SupervisorService

HOST = "fixture.invalid"
ROOT = f"https://{HOST}/api"
IP = "192.0.2.10"


@pytest.fixture(autouse=True)
def no_outbound(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    blocked = Mock(side_effect=AssertionError("Outbound operation attempted"))
    for owner, name in (
        (asyncio, "start_server"),
        (socket, "getaddrinfo"),
        (socket, "gethostbyname"),
        (socket, "create_connection"),
        (socket.socket, "connect"),
        (socket.socket, "connect_ex"),
        (socket.socket, "sendto"),
        (httpx.Client, "send"),
        (httpx.AsyncClient, "send"),
    ):
        monkeypatch.setattr(owner, name, blocked)
    yield
    blocked.assert_not_called()


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        (ROOT, True),
        (ROOT + "/item", True),
        ("https://FIXTURE.invalid:443/api", True),
        ("ftp://fixture.invalid:443/api", False),
        ("https://other.invalid/api", False),
        ("https://fixture.invalid:444/api", False),
        ("https://fixture.invalid:0/api", False),
        ("https://fixture.invalid:bad/api", False),
        ("https://user@fixture.invalid/api", False),
        ("https://192.0.2.10/api", False),
        (ROOT + "ary", False),
        (ROOT + "/../other", False),
        (ROOT + "/%2e%2e/other", False),
    ],
)
def test_proxy_decision(url: str, allowed: bool) -> None:
    proxy = L7EgressProxy(
        EgressProxyPolicy(
            allowed_hosts=[HOST],
            pinned_ips={HOST: IP},
            allowed_ports=[443],
            allowed_paths=["/api"],
        )
    )
    ok, _, address = proxy.check_request("GET", url)
    assert ok is allowed
    assert address == (IP if allowed else None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("location", "changed", "allowed"),
    [
        (None, False, True),
        ("/api/item", False, True),
        ("https://fixture.invalid:443/api", False, True),
        ("http://fixture.invalid:443/api", False, False),
        ("//other.invalid/api", False, False),
        ("/apiary", False, False),
        ("https://fixture.invalid:8443/api", False, False),
        ("/api/item", True, False),
        (None, True, False),
    ],
)
async def test_offline_redirects(location: str | None, changed: bool, allowed: bool) -> None:
    resolver = Mock(side_effect=[[IP], ["192.0.2.11" if changed else IP], [IP]])
    replies = AsyncMock(side_effect=[(302, location), (200, None)] if location else [(200, None)])
    enforcer = EgressEnforcer(resolver=resolver, head_requester=replies)
    scope = ScopeTarget(project_url=ROOT, domains=[HOST], ports=[443], paths=["/api"])
    if allowed:
        result = await enforcer.resolve_and_validate(scope)
        assert result.pinned_ips == {HOST: IP}
        assert replies.await_count == (2 if location else 1)
    else:
        with pytest.raises(EgressPolicyError):
            await enforcer.resolve_and_validate(scope)
        assert replies.await_count <= 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    [
        "current",
        "revoked",
        "changed_url",
        "changed_paths",
        "revision",
        "paused",
        "inactive_approver",
        "demoted_creator",
        "legacy",
        "missing",
        "policy_unavailable",
    ],
)
async def test_current_authorization_and_coverage(
    case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = Project(id=uuid.uuid4(), status=ProjectStatus.ACTIVE, url=ROOT)
    approver = User(id=uuid.uuid4(), role=UserRole.HEAD, is_active=True)
    creator = User(id=uuid.uuid4(), role=UserRole.HEAD, is_active=True)
    scope = AuthorizedScope(
        id=uuid.uuid4(),
        project_id=project.id,
        approved=True,
        approved_by=approver.id,
        approved_at=datetime.now(UTC),
        revision=2,
        approved_url_fingerprint=url_fingerprint(ROOT),
        domains=[HOST],
        ports=[443],
        cidrs=[],
        paths=["/api"],
        max_concurrency=1,
        allow_private=False,
    )
    profile = ScanProfile(
        id=uuid.uuid4(), project_id=project.id, concurrency=1, duration_seconds=300,
        rate_limit=10, modules=[],
    )
    monkeypatch.setattr(ProjectRepository, "get_scan_config", AsyncMock(return_value=profile))
    job = ScanJob(
        profile_id=profile.id, started_at=datetime.now(UTC), concurrency=1,
        duration_seconds=300, rate_limit=10, modules=[],
        id=uuid.uuid4(),
        project_id=project.id,
        created_by=creator.id,
        status=ScanStatus.RUNNING,
        execution_mode=ScanExecutionMode.ORCHESTRATION_TEST,
        scope_snapshot=approved_scope_snapshot(
            project,
            scope,
        ),
    )
    if case == "revoked":
        scope.approved = False
    elif case == "changed_url":
        project.url += "/changed"
    elif case == "changed_paths":
        scope.paths = ["/"]
    elif case == "revision":
        scope.revision += 1
    elif case == "paused":
        project.status = ProjectStatus.PAUSED
    elif case == "inactive_approver":
        approver.is_active = False
    elif case == "demoted_creator":
        creator.role = UserRole.DEVELOPER
    elif case == "legacy":
        job.scope_snapshot = {"approved": True}
    monkeypatch.setattr(ProjectRepository, "get_by_id", AsyncMock(return_value=project))
    monkeypatch.setattr(
        ProjectRepository,
        "get_scope",
        AsyncMock(
            return_value=None if case == "missing" else scope,
        ),
    )
    sessions = MagicMock()
    db = AsyncMock()
    sessions.return_value.__aenter__.return_value = db
    db.scalar.return_value = 0
    db.execute.return_value = MagicMock()
    db.execute.return_value.scalar_one_or_none.return_value = job
    records = {
        (User, creator.id): creator,
        (User, approver.id): approver,
        (ScanCleanupTask, job.id): ScanCleanupTask(job_id=job.id, status="awaiting_terminal"),
    }
    db.get.side_effect = lambda model, key, **_kw: records[(model, key)]
    docker, firewall = MagicMock(), AsyncMock()
    enforcer = EgressEnforcer()
    if case == "policy_unavailable":
        monkeypatch.setattr(enforcer, "has_network_coverage", Mock(return_value=None))
    resolve = AsyncMock()
    monkeypatch.setattr(enforcer, "resolve_and_validate", resolve)
    svc = SupervisorService(docker, enforcer, firewall, sessions)
    firewall.reset_mock()  # Constructor evaluates the injected client for truthiness.
    if case in {"current", "policy_unavailable"}:
        await svc._require_current_scope(db, job)
        reason = "coverage unproven"
    else:
        reason = "authorization|Authorization"
    with pytest.raises(EgressPolicyError, match=reason):
        await svc.spawn_for_job(ContainerSpawnRequest(job_id=str(job.id)))
    resolve.assert_not_called()
    assert not docker.mock_calls and not firewall.mock_calls


@pytest.mark.asyncio
async def test_no_live_defaults() -> None:
    scope = ScopeTarget(project_url=ROOT, domains=[HOST], ports=[443])
    result = await ScopeValidationService().validate(
        project_url=ROOT,
        domains=[HOST],
        cidrs=[],
        ports=[443],
    )
    assert not result.valid and any("unavailable" in error for error in result.errors)
    for enforcer in (
        EgressEnforcer(),
        EgressEnforcer(resolver=lambda _: [IP]),
        EgressEnforcer(head_requester=AsyncMock()),
    ):
        with pytest.raises(EgressPolicyError, match="coverage"):
            await enforcer.resolve_and_validate(scope)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["dns_down", "empty", "timeout", "503", "loop", "no_location"])
async def test_unavailable_policy_denies(case: str) -> None:
    resolver = Mock(return_value=[IP])
    reply = AsyncMock(return_value=(200, None))
    if case == "dns_down":
        resolver.side_effect = OSError("unavailable")
    elif case == "empty":
        resolver.return_value = []
    elif case == "timeout":
        reply.side_effect = TimeoutError()
    elif case == "503":
        reply.return_value = (503, None)
    elif case == "loop":
        reply.return_value = (302, ROOT)
    else:
        reply.return_value = (302, None)
    enforcer = EgressEnforcer(resolver=resolver, head_requester=reply)
    with pytest.raises(EgressPolicyError):
        await enforcer.resolve_and_validate(
            ScopeTarget(
                project_url=ROOT,
                domains=[HOST],
                ports=[443],
                paths=["/api"],
            )
        )
    if case in {"dns_down", "empty"}:
        reply.assert_not_called()
    if case == "loop":
        assert reply.await_count == 10


@pytest.mark.asyncio
async def test_standalone_network_helpers_fail_before_io() -> None:
    with pytest.raises(OSError, match="policy unavailable"):
        default_dns_resolver(HOST)
    with pytest.raises(EgressPolicyError, match="coverage"):
        await default_head_requester(ROOT, pinned_ip=IP)
    with pytest.raises(EgressPolicyError, match="coverage"):
        await L7EgressProxy(EgressProxyPolicy(allowed_hosts=[HOST])).start()


@pytest.mark.asyncio
@pytest.mark.parametrize("domains", [[], ["*.invalid"], ["other.invalid"]])
async def test_no_implicit_host_authorization(domains: list[str]) -> None:
    resolver, reply = Mock(), AsyncMock()
    with pytest.raises(EgressPolicyError, match="approved host"):
        await EgressEnforcer(resolver=resolver, head_requester=reply).resolve_and_validate(
            ScopeTarget(project_url=ROOT, domains=domains, ports=[443]),
        )
    resolver.assert_not_called()
    reply.assert_not_called()
