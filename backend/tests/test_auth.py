import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
from dotenv import dotenv_values
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.rate_limit import limiter
from app.core.security import password_hash
from app.db.session import get_db
from app.main import app
from app.models import AuditLog, Base, User
from app.models.enums import AuditResult, UserRole


def _get_test_database_url() -> str:
    env_test_path = Path(__file__).resolve().parent.parent / ".env.test"
    values = dotenv_values(env_test_path)
    url = values.get("DATABASE_URL")
    if not url:
        raise RuntimeError(f"DATABASE_URL must be set in {env_test_path}")
    return url


@pytest_asyncio.fixture
async def auth_env() -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]], None]:
    """Provision an isolated Postgres schema, seed head & developer users, and bind app."""
    database_url = _get_test_database_url()
    test_schema = f"test_auth_{uuid.uuid4().hex[:12]}"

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

    app.dependency_overrides[get_db] = _override_get_db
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


@pytest.mark.asyncio
async def test_login_sets_cookies_and_me_returns_user(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, session_factory = auth_env

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "head@local", "password": "devpassword", "rememberDevice": False},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"] == "head@local"
    assert body["role"] == "head"
    assert "session" in resp.cookies
    assert "csrf" in resp.cookies

    me_resp = await client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "head@local"

    async with session_factory() as session:
        logs = (
            await session.execute(select(AuditLog).where(AuditLog.action == "auth.login"))
        ).scalars().all()
        assert len(logs) == 1
        assert logs[0].result == AuditResult.SUCCESS


@pytest.mark.asyncio
async def test_wrong_password_401_and_6th_attempt_429(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = auth_env

    for _ in range(5):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "head@local", "password": "wrong-password", "rememberDevice": False},
        )
        assert resp.status_code == 401

    rate_limited = await client.post(
        "/api/v1/auth/login",
        json={"email": "head@local", "password": "wrong-password", "rememberDevice": False},
    )
    assert rate_limited.status_code == 429


@pytest.mark.asyncio
async def test_csrf_missing_on_post_projects_returns_403(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = auth_env

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "head@local", "password": "devpassword", "rememberDevice": False},
    )
    assert login_resp.status_code == 200

    resp = await client.post("/api/v1/projects", json={"name": "Test"})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_me_without_cookie_returns_401(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = auth_env
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_refresh_rotates_session_and_csrf(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = auth_env

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "head@local", "password": "devpassword", "rememberDevice": True},
    )
    assert login_resp.status_code == 200
    old_session = login_resp.cookies["session"]
    old_csrf = login_resp.cookies["csrf"]

    refresh_resp = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": old_csrf},
    )
    assert refresh_resp.status_code == 200
    new_session = refresh_resp.cookies["session"]
    new_csrf = refresh_resp.cookies["csrf"]
    assert new_session != old_session
    assert new_csrf != old_csrf

    # Old session token is revoked and must fail /me
    old_me = await client.get("/api/v1/auth/me", cookies={"session": old_session})
    assert old_me.status_code == 401

    # New session works on /me
    new_me = await client.get("/api/v1/auth/me")
    assert new_me.status_code == 200


@pytest.mark.asyncio
async def test_developer_role_cannot_access_admin_routes(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = auth_env

    dev_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "dev@local", "password": "devpassword", "rememberDevice": False},
    )
    assert dev_login.status_code == 200

    dev_admin = await client.get("/api/v1/admin/status")
    assert dev_admin.status_code == 403

    head_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "head@local", "password": "devpassword", "rememberDevice": False},
    )
    assert head_login.status_code == 200

    head_admin = await client.get("/api/v1/admin/status")
    assert head_admin.status_code == 200
