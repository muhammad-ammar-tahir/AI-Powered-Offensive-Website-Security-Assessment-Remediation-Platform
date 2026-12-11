import uuid
from collections.abc import AsyncGenerator
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from dotenv import dotenv_values
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.routers.projects import get_project_service
from app.core.rate_limit import limiter
from app.core.security import password_hash
from app.db.session import get_db
from app.main import app
from app.models import Base, User
from app.models.enums import UserRole
from app.services.projects import ProjectService
from app.services.scope_validation import ScopeValidationService


def _get_test_database_url() -> str:
    env_test_path = Path(__file__).resolve().parent.parent / ".env.test"
    values = dotenv_values(env_test_path)
    url = values.get("DATABASE_URL")
    if not url:
        raise RuntimeError(f"DATABASE_URL must be set in {env_test_path}")
    return url


def _mock_dns_resolver(_hostname: str) -> list[str]:
    return ["93.184.216.34"]


@pytest_asyncio.fixture
async def scans_env() -> AsyncGenerator[AsyncClient, None]:
    database_url = _get_test_database_url()
    test_schema = f"test_scans_{uuid.uuid4().hex[:12]}"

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
        yield client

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
async def test_scan_launch_guards_and_cancel_lifecycle(
    scans_env: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = scans_env
    mock_delay = MagicMock()
    monkeypatch.setattr("app.services.scans.run_scan.delay", mock_delay)

    csrf = await _login(client, "head@local")
    headers = {"X-CSRF-Token": csrf}

    # Create project
    proj_resp = await client.post(
        "/api/v1/projects",
        json={"name": "Scan Target", "url": "https://scan.example.com", "environment": "staging"},
        headers=headers,
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    passive_payload = {
        "depth": "blackbox",
        "profile": "passive",
        "modules": ["httpx"],
        "concurrency": 2,
        "durationSeconds": 600,
        "rateLimit": 10,
        "acknowledgeRisk": False,
    }

    # 1. Launch without scope approval -> 403
    no_scope_resp = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json=passive_payload,
        headers=headers,
    )
    assert no_scope_resp.status_code == 403

    # Approve scope
    await client.put(
        f"/api/v1/projects/{project_id}/scope",
        json={"domains": ["scan.example.com"], "cidrs": [], "ports": [443], "paths": ["/"]},
        headers=headers,
    )
    app_resp = await client.post(f"/api/v1/projects/{project_id}/scope/approve", headers=headers)
    assert app_resp.status_code == 200

    # 2. Launch without scan_config -> 422
    no_cfg_resp = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json=passive_payload,
        headers=headers,
    )
    assert no_cfg_resp.status_code == 422

    # Save scan_config
    cfg_resp = await client.put(
        f"/api/v1/projects/{project_id}/scan-config",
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
    assert cfg_resp.status_code == 200

    # 3. Risky launch (deep or active) without X-Confirm-Risky + acknowledgeRisk -> 422
    risky_payload = {
        **passive_payload,
        "depth": "deep",
        "profile": "active",
        "acknowledgeRisk": False,
    }
    risky_no_confirm = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json=risky_payload,
        headers=headers,
    )
    assert risky_no_confirm.status_code == 422

    risky_no_header = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json={**risky_payload, "acknowledgeRisk": True},
        headers=headers,
    )
    assert risky_no_header.status_code == 422

    # 4. Risky launch with X-Confirm-Risky: yes and acknowledgeRisk: true -> 201
    risky_ok = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json={**risky_payload, "acknowledgeRisk": True},
        headers={**headers, "X-Confirm-Risky": "yes"},
    )
    assert risky_ok.status_code == 201
    body = risky_ok.json()
    job_id = body["job_id"]
    assert body["status"] == "queued"
    mock_delay.assert_called_once_with(job_id)

    # 5. List project scans & get scan detail
    list_resp = await client.get(f"/api/v1/projects/{project_id}/scans")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    detail_resp = await client.get(f"/api/v1/scans/{job_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["job"]["status"] == "queued"

    # 6. Cancel transitions queued -> aborted, and second cancel returns 409
    cancel_resp = await client.post(f"/api/v1/scans/{job_id}/cancel", headers=headers)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "aborted"

    detail_after = await client.get(f"/api/v1/scans/{job_id}")
    assert detail_after.status_code == 200
    assert detail_after.json()["events_total"] >= 1

    cancel_again = await client.post(f"/api/v1/scans/{job_id}/cancel", headers=headers)
    assert cancel_again.status_code == 409

    # 7. Developer cannot launch or cancel scans -> 403
    dev_csrf = await _login(client, "dev@local")
    dev_launch = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json=passive_payload,
        headers={"X-CSRF-Token": dev_csrf},
    )
    assert dev_launch.status_code == 403

