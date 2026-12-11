import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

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


def _mock_dns_resolver(hostname: str) -> list[str]:
    return ["93.184.216.34"]


@pytest_asyncio.fixture
async def audit_env() -> AsyncGenerator[AsyncClient, None]:
    database_url = _get_test_database_url()
    test_schema = f"test_audit_{uuid.uuid4().hex[:12]}"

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


@pytest.mark.asyncio
async def test_audit_logs_populate_on_project_and_scope_and_enforce_head_role(
    audit_env: AsyncClient,
) -> None:
    client = audit_env

    # Unauthenticated -> 401
    unauth = await client.get("/api/v1/audit-logs")
    assert unauth.status_code == 401

    # Developer -> 403
    dev_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "dev@local", "password": "devpassword", "rememberDevice": False},
    )
    assert dev_login.status_code == 200
    dev_audit = await client.get("/api/v1/audit-logs")
    assert dev_audit.status_code == 403

    # Head -> login, create project, set scope, approve scope
    head_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "head@local", "password": "devpassword", "rememberDevice": False},
    )
    assert head_login.status_code == 200
    head_id = head_login.json()["id"]
    headers = {"X-CSRF-Token": head_login.cookies["csrf"]}

    create_resp = await client.post(
        "/api/v1/projects",
        json={"name": "Audit Target", "url": "https://audit.example.com", "environment": "prod"},
        headers=headers,
    )
    assert create_resp.status_code == 201
    project_id = create_resp.json()["id"]

    await client.put(
        f"/api/v1/projects/{project_id}/scope",
        json={"domains": ["audit.example.com"], "cidrs": [], "ports": [443], "paths": []},
        headers=headers,
    )
    approve_resp = await client.post(
        f"/api/v1/projects/{project_id}/scope/approve",
        headers=headers,
    )
    assert approve_resp.status_code == 200

    # Read audit logs filtered by project_id
    proj_logs_resp = await client.get(
        "/api/v1/audit-logs",
        params={"project_id": project_id, "limit": 2},
    )
    assert proj_logs_resp.status_code == 200
    page1 = proj_logs_resp.json()
    assert len(page1["items"]) == 2
    assert page1["next_cursor"] is not None

    # Fetch page 2 using cursor
    page2_resp = await client.get(
        "/api/v1/audit-logs",
        params={"project_id": project_id, "limit": 2, "cursor": page1["next_cursor"]},
    )
    assert page2_resp.status_code == 200
    page2 = page2_resp.json()
    all_items = page1["items"] + page2["items"]
    actions = [item["action"] for item in all_items]
    assert "project.created" in actions
    assert "scope.updated" in actions
    assert "scope.approved" in actions
    assert all(len(item["hash_chain"]) == 64 for item in all_items)
    assert len({item["hash_chain"] for item in all_items}) == len(all_items)

    # Filter by actor_id and action
    filtered = await client.get(
        "/api/v1/audit-logs",
        params={"actor_id": head_id, "action": "scope.approved"},
    )
    assert filtered.status_code == 200
    assert len(filtered.json()["items"]) == 1
    assert filtered.json()["items"][0]["action"] == "scope.approved"

