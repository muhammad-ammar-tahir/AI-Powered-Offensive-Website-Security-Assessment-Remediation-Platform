import logging
import secrets
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from unittest.mock import patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.responses import Response as StarletteResponse

from app.api.v1.routers.auth import _set_auth_cookies
from app.core.config import get_settings
from app.core.rate_limit import reset_rate_limiter
from app.core.security import hash_session_token, password_hash
from app.db.session import get_db
from app.main import app
from app.models import AuditLog, Base, User, UserSession
from app.models.enums import AuditResult, UserRole


@pytest_asyncio.fixture
async def auth_env(
    test_database_url: str,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]]]:
    """Provision an isolated Postgres schema, seed head & developer users, and bind app."""
    database_url = test_database_url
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

    async def _override_get_db() -> AsyncGenerator[AsyncSession]:
        async with session_factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            yield session

    app.dependency_overrides[get_db] = _override_get_db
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
    old_me = await client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"session={old_session}"},
    )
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


@pytest.mark.asyncio
async def test_session_lifecycle(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, factory = auth_env
    email = f"{uuid.uuid4().hex}@example.test"
    password = secrets.token_urlsafe(24)
    digest = password_hash(password)
    async with factory() as db:
        user = User(email=email, name="Fixture", password_hash=digest, role=UserRole.HEAD)
        db.add(user)
        await db.commit()
        uid = user.id

    caplog.set_level(logging.INFO)
    responses: list[Response] = []

    async def capture(response: Response) -> None:
        responses.append(response)

    client.event_hooks["response"].append(capture)
    credentials = {"email": email, "password": password}
    login = await client.post("/api/v1/auth/login", json=credentials)
    assert login.status_code == 200
    assert set(login.json()) == {"id", "email", "name", "role"}
    old = login.cookies["session"]
    csrf = login.cookies["csrf"]
    assert (await client.post("/api/v1/auth/refresh")).status_code == 403
    headers = {"X-CSRF-Token": csrf}
    rotated = await client.post("/api/v1/auth/refresh", headers=headers)
    assert rotated.status_code == 200
    new = rotated.cookies["session"]
    rotated_csrf = rotated.cookies["csrf"]
    assert old != new and csrf != rotated_csrf
    stale = {"Cookie": f"session={old}; csrf={csrf}", **headers}
    assert (await client.get("/api/v1/auth/me", headers=stale)).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", headers=stale)).status_code == 401
    assert (await client.post("/api/v1/auth/logout", headers=headers)).status_code == 403
    assert (await client.get("/api/v1/admin/status")).status_code == 200
    async with factory() as db:
        await db.execute(update(User).where(User.id == uid).values(role=UserRole.DEVELOPER))
        await db.commit()
    assert (await client.get("/api/v1/auth/me")).json()["role"] == "developer"
    assert (await client.get("/api/v1/admin/status")).status_code == 403
    assert (await client.get("/api/v1/audit-logs")).status_code == 403
    logout = await client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": rotated_csrf})
    assert logout.status_code == 200
    assert not client.cookies
    revoked = {"Cookie": f"session={new}; csrf={rotated_csrf}", "X-CSRF-Token": rotated_csrf}
    assert (await client.get("/api/v1/auth/me", headers=revoked)).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", headers=revoked)).status_code == 401

    again = await client.post("/api/v1/auth/login", json=credentials)
    assert again.status_code == 200
    async with factory() as db:
        await db.execute(update(User).where(User.id == uid).values(is_active=False))
        await db.commit()
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    inactive_csrf = {"X-CSRF-Token": again.cookies["csrf"]}
    assert (await client.post("/api/v1/auth/refresh", headers=inactive_csrf)).status_code == 401
    assert (await client.post("/api/v1/auth/login", json=credentials)).status_code == 401
    async with factory() as db:
        sessions = (await db.scalars(select(UserSession).where(UserSession.user_id == uid))).all()
        assert {s.token_hash for s in sessions if s.revoked_at} == {
            hash_session_token(old),
            hash_session_token(new),
        }
        audit = (await db.scalars(select(AuditLog).where(AuditLog.actor_id == uid))).all()
        assert {a.action for a in audit} == {"auth.login", "auth.logout"}
        observed = caplog.text + str([a.details for a in audit])
        for response in responses:
            observed += response.text + str(
                {k: v for k, v in response.headers.items() if k != "set-cookie"}
            )
        sensitive = [
            password,
            digest,
            get_settings().APP_SECRET_KEY,
            get_settings().SERVICE_AUTH_SECRET,
        ]
        sensitive.extend(value for response in responses for value in response.cookies.values())
        sensitive.extend(s.token_hash for s in sessions)
        sensitive.extend(s.csrf_secret for s in sessions if s.csrf_secret)
        assert not any(secret in observed for secret in sensitive)


@pytest.mark.asyncio
async def test_login_validation_never_echoes_password(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, _ = auth_env
    marker = secrets.token_hex(140)
    response = await client.post(
        "/api/v1/auth/login", json={"email": "fixture@example.test", "password": marker}
    )
    assert response.status_code == 422
    assert marker not in response.text + caplog.text


@pytest.mark.asyncio
async def test_session_without_binding_cannot_refresh(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, factory = auth_env
    raw = secrets.token_urlsafe(32)
    async with factory() as db:
        uid = (await db.execute(select(User.id).limit(1))).scalar_one()
        db.add(
            UserSession(
                user_id=uid,
                token_hash=hash_session_token(raw),
                csrf_secret=None,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        await db.commit()
    token = secrets.token_hex(32)
    headers = {"Cookie": f"session={raw}; csrf={token}", "X-CSRF-Token": token}
    assert (await client.post("/api/v1/auth/refresh", headers=headers)).status_code == 403


@pytest.mark.parametrize("production", [True, False])
@pytest.mark.parametrize("remember", [True, False])
def test_cookie_policy(monkeypatch: pytest.MonkeyPatch, production: bool, remember: bool) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "APP_ENV", "production" if production else "development")
    response = StarletteResponse()
    _set_auth_cookies(response, secrets.token_hex(), secrets.token_hex(), remember)
    cookies = SimpleCookie()
    for header in response.headers.getlist("set-cookie"):
        cookies.load(header)
    assert set(cookies) == {"session", "csrf"}
    for key, cookie in cookies.items():
        assert bool(cookie["httponly"]) == (key == "session")
        assert bool(cookie["secure"]) == production
        assert cookie["samesite"].lower() == "lax" and cookie["path"] == "/"
        assert cookie["max-age"] == (str(settings.SESSION_MAX_AGE_SECONDS) if remember else "")


@pytest.mark.parametrize("env", [None, "test", "staging", "production", "development"])
@pytest.mark.asyncio
async def test_seed_requires_explicit_development(
    monkeypatch: pytest.MonkeyPatch, env: str | None
) -> None:
    from scripts import seed_dev

    if env is None:
        monkeypatch.delenv("APP_ENV", raising=False)
    else:
        monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setattr(get_settings(), "APP_ENV", env or "development")
    with patch.object(
        seed_dev, "AsyncSessionLocal", side_effect=AssertionError("DB boundary")
    ) as db:
        if env == "development":
            with pytest.raises(AssertionError, match="DB boundary"):
                await seed_dev.seed()
        else:
            with pytest.raises(RuntimeError, match="Refusing"):
                await seed_dev.seed()
            db.assert_not_called()


@pytest.mark.asyncio
async def test_signing_rotation_and_bad_hash(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, factory = auth_env
    password = secrets.token_urlsafe(25)
    email = f"{uuid.uuid4().hex}@example.invalid"
    marker = secrets.token_hex(19)
    async with factory() as db:
        user = User(email=email, name="Synthetic", password_hash=marker, role=UserRole.HEAD)
        db.add(user)
        await db.commit()
        uid = user.id
    payload = {"email": email, "password": password}
    failed = await client.post("/api/v1/auth/login", json=payload)
    assert failed.status_code == 401 and failed.json() == {"detail": "Invalid email or password"}
    async with factory() as db:
        await db.execute(
            update(User).where(User.id == uid).values(password_hash=password_hash(password))
        )
        await db.commit()
    login = await client.post("/api/v1/auth/login", json=payload)
    assert login.status_code == 200
    token = login.cookies["session"]
    headers = {"X-CSRF-Token": login.cookies["csrf"]}
    replacement = secrets.token_hex(32)
    monkeypatch.setattr(get_settings(), "APP_SECRET_KEY", replacement)
    assert (await client.post("/api/v1/auth/refresh", headers=headers)).status_code == 403
    # Session hashes are independent of the signing key. Follow the runbook.
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    async with factory() as db:
        await db.execute(
            update(UserSession)
            .where(UserSession.user_id == uid)
            .values(revoked_at=datetime.now(UTC))
        )
        await db.commit()
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    again = await client.post("/api/v1/auth/login", json=payload)
    assert again.status_code == 200 and again.cookies["session"] != token
    fresh = {"X-CSRF-Token": again.cookies["csrf"]}
    assert (await client.post("/api/v1/auth/refresh", headers=fresh)).status_code == 200
    observed = caplog.text + failed.text + again.text
    assert not any(value in observed for value in (replacement, password, marker, token))


@pytest.mark.asyncio
async def test_login_stream_limit(
    auth_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    from app.core.rate_limit import LOGIN_BYTES

    client, _ = auth_env
    marker = secrets.token_hex(12)

    async def chunks() -> AsyncGenerator[bytes]:
        yield b" " * LOGIN_BYTES
        yield marker.encode()
        pytest.fail("Login body read past limit")

    response = await client.post(
        "/api/v1/auth/login", content=chunks(), headers={"Content-Type":"application/json"}
    )
    assert response.status_code == 413 and marker not in response.text
