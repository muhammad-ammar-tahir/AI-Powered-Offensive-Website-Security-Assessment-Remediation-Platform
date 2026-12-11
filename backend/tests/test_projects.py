import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
from dotenv import dotenv_values
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.routers.projects import get_project_service
from app.core.rate_limit import limiter
from app.core.security import password_hash
from app.db.session import get_db
from app.main import app
from app.models import AuditLog, Base, User
from app.models.enums import UserRole
from app.services.projects import ProjectService
from app.services.scans import ScanLaunchService
from app.services.scope_validation import ScopeValidationService


def _get_test_database_url() -> str:
    env_test_path = Path(__file__).resolve().parent.parent / ".env.test"
    values = dotenv_values(env_test_path)
    url = values.get("DATABASE_URL")
    if not url:
        raise RuntimeError(f"DATABASE_URL must be set in {env_test_path}")
    return url


def _mock_dns_resolver(hostname: str) -> list[str]:
    if hostname == "nxdomain.invalid":
        raise OSError("Name or service not known")
    if hostname == "loopback.test":
        return ["127.0.0.1"]
    return ["93.184.216.34"]


@pytest_asyncio.fixture
async def projects_env() -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession]], None
]:
    database_url = _get_test_database_url()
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

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            yield session

    def _override_project_service() -> ProjectService:
        return ProjectService(validator=ScopeValidationService(resolver=_mock_dns_resolver))

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_project_service] = _override_project_service
    limiter.reset()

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
        scope_obj, cfg_obj = await ScanLaunchService.assert_can_launch_scan(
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
