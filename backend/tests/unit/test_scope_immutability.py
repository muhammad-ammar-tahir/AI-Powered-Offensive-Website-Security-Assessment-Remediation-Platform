import importlib.util
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.routers.projects import get_project_service
from app.core.rate_limit import reset_rate_limiter
from app.core.security import password_hash
from app.db.session import get_db
from app.main import app
from app.models import AuthorizedScope, Base, ScanJob, User
from app.models.enums import UserRole
from app.services.projects import ProjectService
from app.services.scope_validation import ScopeValidationService
from app.services.worker_supervisor import supervisor_app


def _mock_dns_resolver(_hostname: str) -> list[str]:
    return ["93.184.216.34"]


@pytest_asyncio.fixture
async def scope_immut_env(
    test_database_url: str,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession], str]]:
    test_schema = f"test_immut_{uuid.uuid4().hex[:12]}"
    sync_engine = create_engine(test_database_url)
    with sync_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{test_schema}"'))
    sync_engine.dispose()

    async_engine = create_async_engine(
        test_database_url,
        execution_options={"schema_translate_map": {None: test_schema}},
    )
    async with async_engine.begin() as async_conn:
        await async_conn.execute(text(f'SET search_path TO "{test_schema}"'))
        await async_conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with factory() as session:
        await session.execute(text(f'SET search_path TO "{test_schema}"'))
        session.add(
            User(
                email="head@local",
                name="Head",
                password_hash=password_hash("devpassword"),
                role=UserRole.HEAD,
                is_active=True,
            )
        )
        await session.commit()

    async def _override_get_db() -> AsyncGenerator[AsyncSession]:
        async with factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            yield session

    def _override_project_service() -> ProjectService:
        return ProjectService(validator=ScopeValidationService(resolver=_mock_dns_resolver))

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_project_service] = _override_project_service
    reset_rate_limiter()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, factory, test_schema

    app.dependency_overrides.clear()
    await async_engine.dispose()
    cleanup_engine = create_engine(test_database_url)
    with cleanup_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
    cleanup_engine.dispose()


@pytest.mark.asyncio
async def test_url_change_invalidates_scope_and_blocks_scan_until_reapproved(
    scope_immut_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory, test_schema = scope_immut_env
    mock_delay = MagicMock()
    monkeypatch.setattr("app.services.scans.run_scan.delay", mock_delay)

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "head@local", "password": "devpassword", "rememberDevice": False},
    )
    assert login_resp.status_code == 200
    headers = {"X-CSRF-Token": login_resp.cookies["csrf"]}

    # 1. Create project + configure scope + approve + configure scan_config
    proj_resp = await client.post(
        "/api/v1/projects",
        json={"name": "Immut Target", "url": "https://one.example.com", "environment": "staging"},
        headers=headers,
    )
    assert proj_resp.status_code == 201
    pid = proj_resp.json()["id"]

    await client.put(
        f"/api/v1/projects/{pid}/scope",
        json={"domains": ["one.example.com"], "cidrs": [], "ports": [443], "paths": ["/"]},
        headers=headers,
    )
    app1 = await client.post(f"/api/v1/projects/{pid}/scope/approve", headers=headers)
    assert app1.status_code == 200
    rev_after_first_approve = app1.json()["revision"]
    assert app1.json()["approved"] is True
    assert app1.json()["approved_url_fingerprint"] is not None

    await client.put(
        f"/api/v1/projects/{pid}/scan-config",
        json={
            "depth": "blackbox",
            "profile": "passive",
            "modules": ["httpx"],
            "concurrency": 2,
            "durationSeconds": 600,
            "rateLimit": 10,
        },
        headers=headers,
    )

    scan_payload = {
        "depth": "blackbox",
        "profile": "passive",
        "modules": ["httpx"],
        "concurrency": 2,
        "durationSeconds": 600,
        "rateLimit": 10,
        "acknowledgeRisk": False,
        "execution_mode": "orchestration_test",
    }

    # 2. Change project URL -> scope.approved becomes False and revision bumps
    patch_resp = await client.patch(
        f"/api/v1/projects/{pid}",
        json={"url": "https://two.example.com"},
        headers=headers,
    )
    assert patch_resp.status_code == 200

    scope_after_url = await client.get(f"/api/v1/projects/{pid}/scope")
    assert scope_after_url.status_code == 200
    assert scope_after_url.json()["approved"] is False
    assert scope_after_url.json()["revision"] == rev_after_first_approve + 1

    # 3. Scan launch MUST be rejected (403) until re-approval
    blocked_launch = await client.post(
        f"/api/v1/projects/{pid}/scans",
        json=scan_payload,
        headers=headers,
    )
    assert blocked_launch.status_code == 403

    mock_delay.assert_not_called()
    # URL edits clear the approver and timestamp. Restore a complete approval
    # before isolating the stale-fingerprint conflict.
    revised = await client.put(
        f"/api/v1/projects/{pid}/scope",
        json={"domains": ["two.example.com"], "cidrs": [], "ports": [443], "paths": ["/"]},
        headers=headers,
    )
    assert revised.status_code == 200
    approved = await client.post(f"/api/v1/projects/{pid}/scope/approve", headers=headers)
    assert approved.status_code == 200
    assert approved.json()["approved_url_fingerprint"] != app1.json()["approved_url_fingerprint"]
    async with factory() as db:
        await db.execute(text(f'SET search_path TO "{test_schema}"'))
        sc = (
            await db.execute(
                select(AuthorizedScope).where(AuthorizedScope.project_id == uuid.UUID(pid))
            )
        ).scalar_one()
        assert sc.approved and sc.approved_at and sc.approved_by
        sc.approved_url_fingerprint = app1.json()["approved_url_fingerprint"]
        await db.commit()

    stale_launch = await client.post(
        f"/api/v1/projects/{pid}/scans",
        json=scan_payload,
        headers=headers,
    )
    assert stale_launch.status_code == 409
    mock_delay.assert_not_called()

    # 4. Re-approve scope -> launch succeeds and freezes scope_snapshot + config_snapshot
    app2 = await client.post(f"/api/v1/projects/{pid}/scope/approve", headers=headers)
    assert app2.status_code == 200

    ok_launch = await client.post(
        f"/api/v1/projects/{pid}/scans",
        json=scan_payload,
        headers=headers,
    )
    assert ok_launch.status_code == 201
    job_id = uuid.UUID(ok_launch.json()["job_id"])

    async with factory() as db:
        await db.execute(text(f'SET search_path TO "{test_schema}"'))
        job = (await db.execute(select(ScanJob).where(ScanJob.id == job_id))).scalar_one()
        assert job.scope_snapshot is not None
        assert job.scope_snapshot["domains"] == ["two.example.com"]
        assert job.scope_snapshot["approved"] is True
        assert job.config_snapshot is not None
        assert job.config_snapshot["modules"] == ["httpx"]

    # 5. Paused project rejects scan launch with 409
    await client.patch(
        f"/api/v1/projects/{pid}",
        json={"status": "paused"},
        headers=headers,
    )
    paused_launch = await client.post(
        f"/api/v1/projects/{pid}/scans",
        json=scan_payload,
        headers=headers,
    )
    assert paused_launch.status_code == 409


@pytest.mark.asyncio
async def test_supervisor_and_firewall_reject_unauthenticated_service_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import secrets

    monkeypatch.setenv("FIREWALL_AUTH_SECRET", secrets.token_hex(32))
    transport = ASGITransport(app=supervisor_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://supervisor") as sup_client:
        no_tok = await sup_client.post("/containers", json={"image": "busybox:latest"})
        assert no_tok.status_code == 401

        bad_tok = await sup_client.post(
            "/containers",
            json={"image": "busybox:latest"},
            headers={"X-Service-Token": "wrong-secret"},
        )
        assert bad_tok.status_code == 403

    firewall_path = (
        Path(__file__).resolve().parent.parent.parent.parent / "firewall" / "app.py"
    )
    spec = importlib.util.spec_from_file_location("firewall_app_mod", firewall_path)
    assert spec is not None and spec.loader is not None
    firewall_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(firewall_mod)

    fw_client = TestClient(firewall_mod.firewall_app)
    endpoint = f"/jobs/{uuid.uuid4()}/rules/absence"
    assert fw_client.get(endpoint).status_code == 401
    assert fw_client.get(endpoint, headers={"X-Service-Token": "wrong-secret"}).status_code == 403
