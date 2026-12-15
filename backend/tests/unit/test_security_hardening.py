import uuid
from collections.abc import AsyncGenerator
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.core.rate_limit import get_client_ip, reset_rate_limiter
from app.core.security import password_hash, password_verify
from app.db.session import get_db
from app.main import app
from app.models import Base, Project, ProjectMember, ScanJob, User
from app.models.enums import ProjectStatus, ScanDepth, ScanProfileName, ScanStatus, UserRole
from app.security.project_access import (
    require_project_owner,
    require_project_read,
    require_project_write,
)


@pytest_asyncio.fixture
async def rbac_env(
    test_database_url: str,
) -> AsyncGenerator[dict[str, object]]:
    test_schema = f"test_rbac_{uuid.uuid4().hex[:12]}"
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

    hashed = password_hash("devpassword")
    async with factory() as session:
        await session.execute(text(f'SET search_path TO "{test_schema}"'))
        head = User(
            email="head@local",
            name="Head",
            password_hash=hashed,
            role=UserRole.HEAD,
            is_active=True,
        )
        owner = User(
            email="owner@local",
            name="Owner Dev",
            password_hash=hashed,
            role=UserRole.DEVELOPER,
            is_active=True,
        )
        member = User(
            email="member@local",
            name="Member Dev",
            password_hash=hashed,
            role=UserRole.DEVELOPER,
            is_active=True,
        )
        outsider = User(
            email="outsider@local",
            name="Outsider Dev",
            password_hash=hashed,
            role=UserRole.DEVELOPER,
            is_active=True,
        )
        session.add_all([head, owner, member, outsider])
        await session.flush()

        project = Project(
            name="RBAC Target",
            url="https://rbac.example.com",
            environment="staging",
            owner_id=owner.id,
            status=ProjectStatus.ACTIVE,
        )
        session.add(project)
        await session.flush()

        session.add(
            ProjectMember(project_id=project.id, user_id=member.id, role=UserRole.DEVELOPER)
        )
        job = ScanJob(
            project_id=project.id,
            created_by=head.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            status=ScanStatus.QUEUED,
            stage="queued",
            progress=0,
        )
        session.add(job)
        await session.commit()

        users = {"head": head, "owner": owner, "member": member, "outsider": outsider}

    async def _override_get_db() -> AsyncGenerator[AsyncSession]:
        async with factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    reset_rate_limiter()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "client": client,
            "factory": factory,
            "test_schema": test_schema,
            "project": project,
            "job": job,
            "users": users,
        }

    app.dependency_overrides.clear()
    await async_engine.dispose()
    cleanup_engine = create_engine(test_database_url)
    with cleanup_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
    cleanup_engine.dispose()


@pytest.mark.asyncio
async def test_project_access_unit_dependencies(rbac_env: dict[str, object]) -> None:
    factory = rbac_env["factory"]
    test_schema = str(rbac_env["test_schema"])
    project = rbac_env["project"]
    users = rbac_env["users"]
    assert isinstance(factory, async_sessionmaker)
    assert isinstance(project, Project)
    assert isinstance(users, dict)

    head: User = users["head"]
    owner: User = users["owner"]
    member: User = users["member"]
    outsider: User = users["outsider"]

    async with factory() as db:
        await db.execute(text(f'SET search_path TO "{test_schema}"'))

        # Read & Write allowed for head, owner, member
        for u in (head, owner, member):
            assert await require_project_read(db, u, project) is project
            assert await require_project_write(db, u, project) is project

        # Read & Write denied for outsider
        with pytest.raises(HTTPException) as exc_r:
            await require_project_read(db, outsider, project)
        assert exc_r.value.status_code == 403

        with pytest.raises(HTTPException) as exc_w:
            await require_project_write(db, outsider, project)
        assert exc_w.value.status_code == 403

        # Owner allowed for head and owner, denied for member and outsider
        assert require_project_owner(head, project) is project
        assert require_project_owner(owner, project) is project
        for u in (member, outsider):
            with pytest.raises(HTTPException) as exc_o:
                require_project_owner(u, project)
            assert exc_o.value.status_code == 403


@pytest.mark.asyncio
async def test_non_member_gets_403_on_every_project_and_scan_endpoint(
    rbac_env: dict[str, object],
) -> None:
    client = rbac_env["client"]
    project = rbac_env["project"]
    job = rbac_env["job"]
    assert isinstance(client, AsyncClient)
    assert isinstance(project, Project)
    assert isinstance(job, ScanJob)

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "outsider@local", "password": "devpassword", "rememberDevice": False},
    )
    assert login_resp.status_code == 200
    headers = {"X-CSRF-Token": login_resp.cookies["csrf"]}

    pid = str(project.id)
    jid = str(job.id)

    scan_cfg_body: dict[str, object] = {
        "depth": "blackbox",
        "profile": "passive",
        "modules": ["httpx"],
        "concurrency": 1,
        "durationSeconds": 60,
        "rateLimit": 1,
    }
    scope_body: dict[str, object] = {
        "domains": ["x.com"],
        "cidrs": [],
        "ports": [443],
        "paths": [],
    }
    endpoints: list[tuple[str, str, dict[str, object] | None]] = [
        ("GET", f"/api/v1/projects/{pid}", None),
        ("PATCH", f"/api/v1/projects/{pid}", {"name": "Hacked"}),
        ("DELETE", f"/api/v1/projects/{pid}", None),
        ("GET", f"/api/v1/projects/{pid}/scope", None),
        ("PUT", f"/api/v1/projects/{pid}/scope", scope_body),
        ("POST", f"/api/v1/projects/{pid}/scope/validate", None),
        ("POST", f"/api/v1/projects/{pid}/scope/approve", None),
        ("GET", f"/api/v1/projects/{pid}/scan-config", None),
        ("PUT", f"/api/v1/projects/{pid}/scan-config", scan_cfg_body),
        ("POST", f"/api/v1/projects/{pid}/scans", scan_cfg_body),
        ("GET", f"/api/v1/projects/{pid}/scans", None),
        ("POST", f"/api/v1/scans/{jid}/cancel", None),
        ("GET", f"/api/v1/scans/{jid}", None),
    ]

    for method, url, body in endpoints:
        resp = await client.request(method, url, json=body, headers=headers)
        assert resp.status_code == 403, f"Expected 403 on {method} {url}, got {resp.status_code}"


@pytest.mark.asyncio
async def test_session_bound_csrf_rejects_forged_matching_cookie_header(
    rbac_env: dict[str, object],
) -> None:
    client = rbac_env["client"]
    project = rbac_env["project"]
    assert isinstance(client, AsyncClient)
    assert isinstance(project, Project)

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "head@local", "password": "devpassword", "rememberDevice": False},
    )
    assert login_resp.status_code == 200

    # Replace csrf cookie with an attacker-chosen value matching X-CSRF-Token header
    client.cookies.set("csrf", "forged-csrf-token")
    resp = await client.patch(
        f"/api/v1/projects/{project.id}",
        json={"name": "Forged"},
        headers={"X-CSRF-Token": "forged-csrf-token"},
    )
    assert resp.status_code == 403


def test_trusted_proxies_xff_and_bcrypt_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. X-Forwarded-For ignored from untrusted peer
    monkeypatch.setenv("TRUSTED_PROXIES", "10.0.0.0/8")
    get_settings.cache_clear()
    req_untrusted = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.5"),
        headers={"x-forwarded-for": "1.2.3.4"},
    )
    assert get_client_ip(req_untrusted) == "203.0.113.5"  # type: ignore[arg-type]

    # 2. X-Forwarded-For trusted from configured CIDR
    req_trusted = SimpleNamespace(
        client=SimpleNamespace(host="10.1.2.3"),
        headers={"x-forwarded-for": "198.51.100.77, 10.1.2.3"},
    )
    assert get_client_ip(req_trusted) == "198.51.100.77"  # type: ignore[arg-type]
    get_settings.cache_clear()

    # 3. Bcrypt password byte bounds -> 422, invalid hash -> 400
    with pytest.raises(HTTPException) as exc_short:
        password_hash("short")
    assert exc_short.value.status_code == 422

    with pytest.raises(HTTPException) as exc_long:
        password_hash("a" * 73)
    assert exc_long.value.status_code == 422

    with pytest.raises(HTTPException) as exc_bad_hash:
        password_verify("devpassword", "not-a-bcrypt-hash")
    assert exc_bad_hash.value.status_code == 400


def test_ws_rejects_disallowed_origin() -> None:
    client = TestClient(app)
    with (
        pytest.raises(WebSocketDisconnect) as exc_origin,
        client.websocket_connect(
            f"/api/v1/ws/scans/{uuid.uuid4()}",
            headers={"Origin": "https://evil.attacker.example"},
        ),
    ):
        pass
    assert exc_origin.value.code == 4403
