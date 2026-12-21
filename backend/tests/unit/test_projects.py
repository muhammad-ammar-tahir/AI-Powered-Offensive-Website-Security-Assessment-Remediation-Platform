import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.routers.projects import get_project_service
from app.core.rate_limit import reset_rate_limiter
from app.core.security import password_hash
from app.db.session import get_db
from app.main import app
from app.models import AuditLog, Base, ProjectMember, User
from app.models.enums import AuditResult, UserRole
from app.schemas.projects import ScopeValidationResponse
from app.services.audit import AuditService
from app.services.projects import ProjectService, url_fingerprint
from app.services.scans import ScanLaunchService
from app.services.scope_validation import ScopeValidationService


def _mock_dns_resolver(hostname: str) -> list[str]:
    if hostname == "nxdomain.invalid":
        raise OSError("Name or service not known")
    if hostname == "loopback.test":
        return ["127.0.0.1"]
    return ["93.184.216.34"]


@pytest_asyncio.fixture
async def projects_env(
    test_database_url: str,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]]]:
    database_url = test_database_url
    test_schema = f"test_projects_{uuid.uuid4().hex[:12]}"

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

    hashed_pw = password_hash("devpassword")
    async with session_factory() as session:
        await session.execute(text(f'SET search_path TO "{test_schema}"'))
        session.add_all(
            [
                User(
                    email="head@local",
                    name="Head User",
                    password_hash=hashed_pw,
                    role=UserRole.HEAD,
                    is_active=True,
                ),
                User(
                    email="dev@local",
                    name="Developer User",
                    password_hash=hashed_pw,
                    role=UserRole.DEVELOPER,
                    is_active=True,
                ),
            ]
        )
        await session.commit()

    async def _override_get_db() -> AsyncGenerator[AsyncSession]:
        async with session_factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            yield session

    def _override_project_service() -> ProjectService:
        return ProjectService(validator=ScopeValidationService(resolver=_mock_dns_resolver))

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_project_service] = _override_project_service
    reset_rate_limiter()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, session_factory

    app.dependency_overrides.clear()
    await async_engine.dispose()
    cleanup_engine = create_engine(database_url)
    with cleanup_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
    cleanup_engine.dispose()


async def _login(client: AsyncClient, email: str) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "devpassword", "rememberDevice": False},
    )
    assert resp.status_code == 200
    return resp.cookies["csrf"]


@pytest.mark.asyncio
async def test_projects_full_crud_scope_approve_and_scan_launch_guard(
    projects_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, session_factory = projects_env
    csrf = await _login(client, "head@local")
    headers = {"X-CSRF-Token": csrf}

    # Create project
    create_resp = await client.post(
        "/api/v1/projects",
        json={
            "name": "Acme Web Portal",
            "url": "https://portal.example.com",
            "environment": "staging",
            "description": "Primary customer portal",
        },
        headers=headers,
    )
    assert create_resp.status_code == 201
    project = create_resp.json()
    project_id = project["id"]
    assert project["status"] == "active"

    # List with filters & search
    list_resp = await client.get(
        "/api/v1/projects",
        params={"environment": "staging", "status": "active", "search": "Acme"},
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Get & Patch
    get_resp = await client.get(f"/api/v1/projects/{project_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["name"] == "Acme Web Portal"

    patch_resp = await client.patch(
        f"/api/v1/projects/{project_id}",
        json={"description": "Updated description"},
        headers=headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["description"] == "Updated description"

    # Configure scope
    put_scope = await client.put(
        f"/api/v1/projects/{project_id}/scope",
        json={
            "domains": ["portal.example.com"],
            "cidrs": ["93.184.216.0/24"],
            "ports": [80, 443],
            "paths": ["/"],
        },
        headers=headers,
    )
    assert put_scope.status_code == 200
    assert put_scope.json()["approved"] is False

    # Validate without approving
    val_resp = await client.post(
        f"/api/v1/projects/{project_id}/scope/validate",
        headers=headers,
    )
    assert val_resp.status_code == 200
    assert val_resp.json()["valid"] is True

    get_scope = await client.get(f"/api/v1/projects/{project_id}/scope")
    assert get_scope.status_code == 200
    assert get_scope.json()["approved"] is False

    # Boundary guard: scan cannot launch before scope approval
    async with session_factory() as session:
        with pytest.raises(HTTPException) as exc_unapproved:
            await ScanLaunchService.assert_can_launch_scan(session, uuid.UUID(project_id))
        assert exc_unapproved.value.status_code == 403

    # Approve scope
    approve_resp = await client.post(
        f"/api/v1/projects/{project_id}/scope/approve",
        headers=headers,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["approved"] is True
    assert approve_resp.json()["approved_by"] is not None
    assert approve_resp.json()["approved_at"] is not None

    # Boundary guard: scan cannot launch without scan_config
    async with session_factory() as session:
        with pytest.raises(HTTPException) as exc_noconfig:
            await ScanLaunchService.assert_can_launch_scan(session, uuid.UUID(project_id))
        assert exc_noconfig.value.status_code == 422

    # Configure scan_config
    put_cfg = await client.put(
        f"/api/v1/projects/{project_id}/scan-config",
        json={
            "depth": "blackbox",
            "profile": "passive",
            "modules": ["httpx", "nuclei"],
            "concurrency": 4,
            "durationSeconds": 1800,
            "rateLimit": 10,
        },
        headers=headers,
    )
    assert put_cfg.status_code == 200
    assert put_cfg.json()["modules"] == ["httpx", "nuclei"]

    get_cfg = await client.get(f"/api/v1/projects/{project_id}/scan-config")
    assert get_cfg.status_code == 200
    assert get_cfg.json()["concurrency"] == 4

    # Boundary guard succeeds now
    async with session_factory() as session:
        scope_obj, cfg_obj, _ = await ScanLaunchService.assert_can_launch_scan(
            session, uuid.UUID(project_id)
        )
        assert scope_obj.approved is True
        assert cfg_obj.concurrency == 4

    # Soft delete (archive)
    del_resp = await client.delete(f"/api/v1/projects/{project_id}", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "archived"

    # Verify audit log entries
    async with session_factory() as session:
        actions = list(
            (await session.execute(select(AuditLog.action))).scalars().all()
        )
        for expected in (
            "project.created",
            "project.updated",
            "scope.updated",
            "scope.validated",
            "scope.approved",
            "scan_config.updated",
            "project.archived",
        ):
            assert expected in actions


@pytest.mark.asyncio
async def test_unauthenticated_401_and_developer_forbidden_403_and_bad_payload_422(
    projects_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = projects_env

    # 401 without session
    unauth = await client.get("/api/v1/projects")
    assert unauth.status_code == 401

    # Login as head to create project
    head_csrf = await _login(client, "head@local")
    create_resp = await client.post(
        "/api/v1/projects",
        json={"name": "Role Check App", "url": "https://app.example.com", "environment": "prod"},
        headers={"X-CSRF-Token": head_csrf},
    )
    assert create_resp.status_code == 201
    project_id = create_resp.json()["id"]

    # 422 bad payload
    bad_project = await client.post(
        "/api/v1/projects",
        json={"name": "X", "url": "not-a-url", "environment": "prod"},
        headers={"X-CSRF-Token": head_csrf},
    )
    assert bad_project.status_code == 422

    # Switch to developer
    dev_csrf = await _login(client, "dev@local")
    dev_headers = {"X-CSRF-Token": dev_csrf}

    # Developer cannot approve scope -> 403
    dev_approve = await client.post(
        f"/api/v1/projects/{project_id}/scope/approve",
        headers=dev_headers,
    )
    assert dev_approve.status_code == 403

    # Developer cannot edit scan_config -> 403
    dev_cfg = await client.put(
        f"/api/v1/projects/{project_id}/scan-config",
        json={
            "depth": "blackbox",
            "profile": "passive",
            "modules": ["httpx"],
            "concurrency": 2,
            "durationSeconds": 600,
            "rateLimit": 5,
        },
        headers=dev_headers,
    )
    assert dev_cfg.status_code == 403


@pytest.mark.asyncio
async def test_scope_validation_edge_cases_loopback_metadata_and_dns_failure(
    projects_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = projects_env
    csrf = await _login(client, "head@local")
    headers = {"X-CSRF-Token": csrf}

    create_resp = await client.post(
        "/api/v1/projects",
        json={"name": "Edge Case App", "url": "https://edge.example.com", "environment": "staging"},
        headers=headers,
    )
    assert create_resp.status_code == 201
    project_id = create_resp.json()["id"]

    # 1. Loopback CIDR rejected on validate and approve
    await client.put(
        f"/api/v1/projects/{project_id}/scope",
        json={
            "domains": ["edge.example.com"],
            "cidrs": ["127.0.0.0/8"],
            "ports": [443],
            "paths": [],
        },
        headers=headers,
    )
    val_loopback = await client.post(
        f"/api/v1/projects/{project_id}/scope/validate",
        headers=headers,
    )
    assert val_loopback.status_code == 200
    assert val_loopback.json()["valid"] is False

    app_loopback = await client.post(
        f"/api/v1/projects/{project_id}/scope/approve",
        headers=headers,
    )
    assert app_loopback.status_code == 422

    # 2. Metadata CIDR (169.254.169.254/32) rejected
    await client.put(
        f"/api/v1/projects/{project_id}/scope",
        json={
            "domains": ["edge.example.com"],
            "cidrs": ["169.254.169.254/32"],
            "ports": [80],
            "paths": [],
        },
        headers=headers,
    )
    app_meta = await client.post(
        f"/api/v1/projects/{project_id}/scope/approve",
        headers=headers,
    )
    assert app_meta.status_code == 422

    # 3. DNS failure rejected
    await client.put(
        f"/api/v1/projects/{project_id}/scope",
        json={"domains": ["nxdomain.invalid"], "cidrs": [], "ports": [443], "paths": []},
        headers=headers,
    )
    val_dns = await client.post(
        f"/api/v1/projects/{project_id}/scope/validate",
        headers=headers,
    )
    assert val_dns.status_code == 200
    assert val_dns.json()["valid"] is False

    app_dns = await client.post(
        f"/api/v1/projects/{project_id}/scope/approve",
        headers=headers,
    )
    assert app_dns.status_code == 422

    # 4. Private CIDR rejected unless allow_private=True
    await client.put(
        f"/api/v1/projects/{project_id}/scope",
        json={
            "domains": ["edge.example.com"],
            "cidrs": ["10.10.0.0/16"],
            "ports": [443],
            "paths": [],
        },
        headers=headers,
    )
    app_priv_blocked = await client.post(
        f"/api/v1/projects/{project_id}/scope/approve",
        headers=headers,
    )
    assert app_priv_blocked.status_code == 422

    app_priv_allowed = await client.post(
        f"/api/v1/projects/{project_id}/scope/approve",
        json={"allow_private": True},
        headers=headers,
    )
    assert app_priv_allowed.status_code == 200
    assert app_priv_allowed.json()["approved"] is True
    assert app_priv_allowed.json()["allow_private"] is True


@pytest_asyncio.fixture
async def access_project(
    projects_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> tuple[AsyncClient, dict[str, User], str]:
    client, factory = projects_env
    async with factory() as db:
        head = (await db.scalars(select(User).where(User.role == UserRole.HEAD))).one()
        owner = (await db.scalars(select(User).where(User.role == UserRole.DEVELOPER))).one()
        users = {"head": head, "owner": owner}
        for name in ("member", "other"):
            users[name] = User(
                name=name,
                email=f"{uuid.uuid4().hex}@example.test",
                password_hash=owner.password_hash,
                role=UserRole.DEVELOPER,
            )
            db.add(users[name])
        await db.commit()
    client.headers["X-CSRF-Token"] = await _login(client, owner.email)
    created = await client.post(
        "/api/v1/projects",
        json={"url": "https://fixture.test", "name": "Fixture", "environment": "test"},
    )
    assert created.status_code == 201
    assert created.json()["owner_id"] == str(owner.id)
    pid = created.json()["id"]
    async with factory() as db:
        db.add(ProjectMember(project_id=uuid.UUID(pid), user_id=users["member"].id))
        await db.commit()
    route = f"/api/v1/projects/{pid}"
    result = await client.put(route + "/scope", json=DRAFT)
    assert result.status_code == 200
    client.headers["X-CSRF-Token"] = await _login(client, head.email)
    approved = await client.post(route + "/scope/approve")
    assert approved.status_code == 200
    return client, users, route


DRAFT = {"domains": ["fixture.test"], "ports": [443], "paths": ["/old"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["member", "owner", "other"])
async def test_project_write_boundaries(
    access_project: tuple[AsyncClient, dict[str, User], str], role: str
) -> None:
    client, users, route = access_project
    project = (await client.get(route)).json()
    scope = (await client.get(route + "/scope")).json()
    client.headers["X-CSRF-Token"] = await _login(client, users[role].email)
    assert (await client.get(route)).status_code == (403 if role == "other" else 200)
    assert (await client.get("/api/v1/projects")).json()["total"] == (0 if role == "other" else 1)
    other = str(users["other"].id)
    create = await client.post(
        "/api/v1/projects",
        json={
            "name": "Wrong owner",
            "environment": "test",
            "url": "https://other.test",
            "owner_id": str(users["head"].id),
        },
    )
    assert create.status_code == 403
    denied = [
        ("PATCH", route, {"owner_id": other, "name": "No change"}),
        ("PATCH", route, {"owner_id": None}),
        ("PUT", route + "/scope", {**DRAFT, "allow_private": True}),
        ("POST", route + "/scope/approve", {"allow_private": True}),
        ("POST", route + "/scope/validate", {"allow_private": True}),
    ]
    if role != "owner":
        denied.extend(
            [
                ("PATCH", route, {"status": "archived"}),
                ("DELETE", route, {}),
                ("PATCH", route, {"url": "https://other.test"}),
                ("PUT", route + "/scope", DRAFT),
            ]
        )
    if role == "other":
        denied.append(("PATCH", route, {"name": "Cross-project"}))
    for method, url, body in denied:
        response = await client.request(method, url, json=body)
        assert response.status_code == 403, (method, url, response.status_code)
    client.headers["X-CSRF-Token"] = await _login(client, users["head"].email)
    assert (await client.get("/api/v1/projects")).json()["total"] == 1
    assert (await client.get(route)).json() == project
    assert (await client.get(route + "/scope")).json() == scope


@pytest.mark.asyncio
async def test_authorized_edits_and_transfer(
    access_project: tuple[AsyncClient, dict[str, User], str],
) -> None:
    client, users, route = access_project
    client.headers["X-CSRF-Token"] = await _login(client, users["member"].email)
    assert (await client.patch(route, json={"description": "Edited"})).status_code == 200
    scope = (await client.get(route + "/scope")).json()
    assert scope["approved"]
    client.headers["X-CSRF-Token"] = await _login(client, users["owner"].email)
    changed = await client.patch(route, json={"url": "https://fixture.test/new"})
    assert changed.status_code == 200
    draft = (await client.get(route + "/scope")).json()
    assert draft["revision"] == scope["revision"] + 1
    assert not draft["approved"]
    for key in ("approved_by", "approved_at", "approved_url_fingerprint"):
        assert draft[key] is None
    client.headers["X-CSRF-Token"] = await _login(client, users["head"].email)
    approved = await client.post(
        route + "/scope/approve", json={"expected_revision": draft["revision"]}
    )
    assert approved.status_code == 200
    assert approved.json()["approved_url_fingerprint"] == url_fingerprint(changed.json()["url"])
    assert approved.json()["revision"] == draft["revision"] + 1
    assert (await client.get(route + "/scope")).json() == approved.json()
    owner = str(users["other"].id)
    transfer = await client.patch(route, json={"owner_id": owner})
    assert transfer.status_code == 200 and transfer.json()["owner_id"] == owner
    assert (await client.get(route + "/scope")).json()["approved"] is False
    client.headers["X-CSRF-Token"] = await _login(client, users["owner"].email)
    assert (await client.delete(route)).status_code == 403
    client.headers["X-CSRF-Token"] = await _login(client, users["other"].email)
    assert (await client.delete(route)).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("edit", ["scope", "url"])
async def test_edit_during_approval(
    access_project: tuple[AsyncClient, dict[str, User], str],
    edit: str,
) -> None:
    client, _, route = access_project
    original = await client.put(route + "/scope", json=DRAFT)
    revision = original.json()["revision"]
    entered, resume = asyncio.Event(), asyncio.Event()

    async def paused(**kwargs: Any) -> ScopeValidationResponse:
        result = await ScopeValidationService(resolver=_mock_dns_resolver).validate(**kwargs)
        assert result.valid
        entered.set()
        await resume.wait()
        return result

    service = ProjectService()
    with patch.object(service._validator, "validate", side_effect=paused):
        previous = app.dependency_overrides[get_project_service]
        app.dependency_overrides[get_project_service] = lambda: service
        try:
            async with asyncio.timeout(10), asyncio.TaskGroup() as group:
                approval = group.create_task(client.post(route + "/scope/approve"))
                await entered.wait()
                if edit == "scope":
                    saved = await client.put(route + "/scope", json={**DRAFT, "paths": ["/new"]})
                else:
                    saved = await client.patch(route, json={"url": "https://fixture.test/new"})
                assert saved.status_code == 200
                latest = (await client.get(route + "/scope")).json()
                resume.set()
        finally:
            app.dependency_overrides[get_project_service] = previous
    assert approval.result().status_code == 409
    assert latest["revision"] == revision + 1
    if edit == "scope":
        assert latest["paths"] == ["/new"]
    else:
        assert (await client.get(route)).json()["url"] == "https://fixture.test/new"
    assert not latest["approved"] and latest["approved_url_fingerprint"] is None
    assert (await client.get(route + "/scope")).json() == latest
    stale = await client.post(route + "/scope/approve", json={"expected_revision": revision})
    assert stale.status_code == 409
    assert (await client.get(route + "/scope")).json() == latest


@pytest.mark.asyncio
async def test_forged_authorization_fields_leave_approved_scope_unchanged(
    access_project: tuple[AsyncClient, dict[str, User], str],
) -> None:
    client, users, route = access_project
    original = (await client.get(route + "/scope")).json()
    client.headers["X-CSRF-Token"] = await _login(client, users["owner"].email)
    forged = {**DRAFT, "approved": True, "revision": 99, "approved_by": str(users["head"].id)}
    assert (await client.put(route + "/scope", json=forged)).status_code == 422
    assert (await client.get(route + "/scope")).json() == original
    client.headers["X-CSRF-Token"] = await _login(client, users["head"].email)
    missing = await client.patch(route, json={"owner_id": str(uuid.uuid4())})
    assert missing.status_code == 422
    assert (await client.get(route)).json()["owner_id"] == str(users["owner"].id)
    assert (await client.get(route + "/scope")).json() == original


SETTINGS = {
    "depth": "blackbox",
    "profile": "passive",
    "modules": ["httpx", "testssl"],
    "concurrency": 1,
    "durationSeconds": 300,
    "rateLimit": 1,
}


@pytest.mark.asyncio
async def test_config_input_contract(
    access_project: tuple[AsyncClient, dict[str, User], str],
) -> None:
    client, _, route = access_project
    path = route + "/scan-config"
    invalid: list[dict[str, object]] = [
        {"depth": "unknown"},
        {"profile": "unknown"},
        {"modules": []},
        {"modules": ["httpx", "httpx"]},
        {"modules": ["unknown"]},
        {"concurrency": 0},
        {"concurrency": 21},
        {"concurrency": True},
        {"durationSeconds": 299},
        {"durationSeconds": 28801},
        {"rateLimit": 0},
        {"rateLimit": 201},
        {"extra": 1},
    ]
    for values in invalid:
        result = await client.put(path, json={**SETTINGS, **values})
        assert result.status_code == 422, values
    assert (await client.get(path)).status_code == 404
    assert await config_events(client, route) == []


async def config_events(client: AsyncClient, route: str) -> list[dict[str, Any]]:
    page = await client.get(
        "/api/v1/audit-logs",
        params={"project_id": route.split("/")[-1], "action": "scan_config.updated"},
    )
    assert page.status_code == 200
    return list(page.json()["items"])


@pytest.mark.asyncio
async def test_config_concurrent_updates_and_isolation(
    access_project: tuple[AsyncClient, dict[str, User], str],
) -> None:
    client, users, route = access_project
    path = route + "/scan-config"
    created = await client.put(path, json=SETTINGS)
    assert created.status_code == 200
    saved = created.json()
    assert all(saved[k] == v for k, v in SETTINGS.items())
    assert (await client.get(path)).json() == saved
    version = {"expected_updated_at": saved["updated_at"]}
    change = {
        **SETTINGS,
        "depth": "deep",
        "profile": "custom",
        "concurrency": 20,
        "durationSeconds": 28800,
        "rateLimit": 200,
    }
    results = await asyncio.gather(
        client.put(path, json=change, params=version),
        client.put(path, json={**change, "rateLimit": 150}, params=version),
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    winner = next(r.json() for r in results if r.status_code == 200)
    assert winner["updated_at"] != saved["updated_at"]
    assert winner["id"] == saved["id"]
    assert (await client.put(path, json=SETTINGS, params=version)).status_code == 409
    assert (await client.put(path, json=SETTINGS)).status_code == 409
    assert (await client.get(path)).json() == winner
    logs = await config_events(client, route)
    assert len(logs) == 2
    assert logs[0]["details"]["profile"] == "custom"
    other = await client.post(
        "/api/v1/projects",
        json={
            "name": "Other",
            "environment": "test",
            "url": "https://other.invalid",
        },
    )
    assert other.status_code == 201
    second = "/api/v1/projects/" + other.json()["id"]
    assert (await client.get(second + "/scan-config")).status_code == 404
    assert (await client.put(second + "/scan-config", json=SETTINGS)).status_code == 200
    assert len(await config_events(client, second)) == 1
    assert await config_events(client, route) == logs
    client.headers["X-CSRF-Token"] = await _login(client, users["owner"].email)
    assert (await client.get(path)).json() == winner
    assert (await client.get(second + "/scan-config")).status_code == 403
    assert (await client.put(path, json=change, params=version)).status_code == 403
    assert (
        await client.get("/api/v1/audit-logs", params={"project_id": saved["project_id"]})
    ).status_code == 403


@pytest.mark.asyncio
async def test_config_and_audit_rollback(
    access_project: tuple[AsyncClient, dict[str, User], str],
) -> None:
    client, _, route = access_project
    path = route + "/scan-config"
    saved = (await client.put(path, json=SETTINGS)).json()
    before = await config_events(client, route)
    assert len(before) == 1

    async def fail_commit(db: AsyncSession) -> None:
        await db.flush()
        rows = await db.scalars(select(AuditLog).where(AuditLog.action == "scan_config.updated"))
        assert len(rows.all()) == 2
        raise HTTPException(status_code=503, detail="Fixture rollback")

    with patch.object(AsyncSession, "commit", fail_commit):
        result = await client.put(
            path,
            params={"expected_updated_at": saved["updated_at"]},
            json={**SETTINGS, "rateLimit": 100},
        )
        assert result.status_code == 503
    assert (await client.get(path)).json() == saved
    assert await config_events(client, route) == before


@pytest.mark.asyncio
async def test_audit_tied_cursor_filter_and_redaction(
    access_project: tuple[AsyncClient, dict[str, User], str],
    projects_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, users, route = access_project
    _, factory = projects_env
    pid = route.split("/")[-1]
    marker = uuid.uuid4().hex
    when = datetime.now(UTC)
    ids = [uuid.uuid4() for _ in range(4)]
    async with factory() as db:
        for index, row_id in enumerate(ids):
            entry = await AuditService.record(
                db,
                actor_id=users["head"].id,
                actor_email=users["head"].email,
                action="fixture.changed",
                target=pid if index == 0 else str(uuid.uuid4()),
                ip="127.0.0.1",
                result=AuditResult.SUCCESS,
                details={
                    "project_id": pid if index < 3 else str(uuid.uuid4()),
                    "token": marker,
                    "nested": {"password": marker},
                },
            )
            entry.id, entry.timestamp = row_id, when
            await db.flush()
        await db.commit()
    params = {"project_id": pid, "action": "fixture.changed", "limit": "1"}
    observed = []
    for i in range(3):
        resp = await client.get("/api/v1/audit-logs", params=params)
        assert resp.status_code == 200
        page = resp.json()
        assert len(page["items"]) == 1
        observed.append(uuid.UUID(page["items"][0]["id"]))
        assert bool(page["next_cursor"]) == (i < 2)
        params["cursor"] = page["next_cursor"]
    assert observed == sorted(ids[:3], reverse=True)
    assert (await client.get("/api/v1/audit-logs", params={"cursor": "bad"})).status_code == 422
    async with factory() as db:
        details = await db.scalars(select(AuditLog.details).where(AuditLog.id.in_(ids)))
        assert marker not in str(details.all())
    assert marker not in resp.text
