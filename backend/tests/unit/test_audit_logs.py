import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.routers.projects import get_project_service
from app.core.rate_limit import reset_rate_limiter
from app.core.security import password_hash
from app.db.session import get_db
from app.main import app
from app.models import AuditLog, Base, User
from app.models.enums import AuditResult, UserRole
from app.services.audit import AuditService, compute_audit_hash
from app.services.projects import ProjectService
from app.services.scope_validation import ScopeValidationService


def _mock_dns_resolver(hostname: str) -> list[str]:
    return ["93.184.216.34"]


@pytest_asyncio.fixture
async def audit_env(
    test_database_url: str,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]]]:
    database_url = test_database_url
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


@pytest.mark.asyncio
async def test_audit_logs_populate_on_project_and_scope_and_enforce_head_role(
    audit_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = audit_env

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



async def append_event(db: AsyncSession, action: str) -> AuditLog:
    return await AuditService.record(
        db, actor_id=None, actor_email="fixture@audit.invalid", action=action,
        target="fixture", ip="127.0.0.1", result=AuditResult.SUCCESS,
        details={"valid": True},
    )


def expected_hash(row: AuditLog, predecessor: str) -> str:
    return compute_audit_hash(
        prev_hash=predecessor, timestamp=row.timestamp.astimezone(UTC), actor_id=row.actor_id,
        actor_email=row.actor_email, action=row.action, target=row.target, ip=row.ip,
        result=row.result, details=row.details,
    )


@pytest.mark.asyncio
async def test_parallel_audit_writers(
    audit_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    _, factory = audit_env
    barrier = asyncio.Barrier(6)

    async def writer(index: int) -> None:
        async with factory() as db:
            await db.execute(text("SELECT 1"))
            await barrier.wait()
            await append_event(db, f"fixture.{index}")
            await db.commit()

    async with asyncio.timeout(12):
        await asyncio.gather(*(writer(i) for i in range(6)))
    async with factory() as db:
        rows = list(await db.scalars(select(AuditLog).order_by(AuditLog.timestamp, AuditLog.id)))
        assert len(rows) == 6
        prev = "GENESIS"
        for row in rows:
            assert row.hash_chain == expected_hash(row, prev)
            prev = row.hash_chain
        report = await AuditService.verify_chain(db)
        assert report.status == "valid" and report.checked == 6


@pytest.mark.asyncio
async def test_two_records_one_transaction_and_rollback(
    audit_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    _, factory = audit_env
    async with factory() as db:
        first = await append_event(db, "first")
        second = await append_event(db, "second")
        await db.commit()
        assert first.hash_chain == expected_hash(first, "GENESIS")
        assert second.hash_chain == expected_hash(second, first.hash_chain)
        assert first.timestamp < second.timestamp
    async with factory() as db:
        await append_event(db, "discard")
        await db.flush()
        await db.rollback()
    async with asyncio.timeout(5), factory() as db:
        last = await append_event(db, "last")
        await db.commit()
        assert last.hash_chain == expected_hash(last, second.hash_chain)
        report = await AuditService.verify_chain(db)
        assert report.checked == 3 and report.first_discontinuity is None


@pytest.mark.asyncio
async def test_verify_empty_and_legacy_discontinuity(
    audit_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, factory = audit_env
    path = "/api/v1/audit-logs/verify"
    assert (await client.get(path)).status_code == 401
    async with factory() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        empty = await AuditService.verify_chain(db)
        assert empty.checked == 0 and empty.first_discontinuity is None

    for role in ("dev", "head"):
        login = await client.post(
            "/api/v1/auth/login", json={"email": f"{role}@local", "password": "devpassword"},
        )
        assert login.status_code == 200
        response = await client.get(path)
        if role == "dev":
            assert response.status_code == 403
        else:
            assert response.status_code == 200 and response.json()["status"] == "valid"

    marker = uuid.uuid4().hex
    future = datetime.now(UTC) + timedelta(days=1)
    async with factory() as db:
        prefix = list(await db.scalars(select(AuditLog).order_by(AuditLog.timestamp, AuditLog.id)))
        prior = prefix[-1].hash_chain
        # Insert out of UUID order. Row 2 forks from the same predecessor as row 1.
        for index in (3, 2, 1):
            row = AuditLog(
                id=uuid.UUID(int=index), timestamp=future, actor_email="private@audit.invalid",
                action="synthetic", target=marker, ip="127.0.0.1", result=AuditResult.SUCCESS,
                details={"historical": marker, "index": index},
            )
            row.hash_chain = expected_hash(row, prior)
            db.add(row)
        await db.commit()
        before = list((await db.execute(select(AuditLog.__table__).order_by(AuditLog.id))).all())
    async with factory() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        await db.execute(text("SET LOCAL TIME ZONE 'Asia/Karachi'"))
        report = await AuditService.verify_chain(db)
        assert report.first_discontinuity == len(prefix) + 2
    checked = await client.get(path)
    assert checked.headers["cache-control"] == "no-store"
    assert "Preserve database" in checked.headers["X-Audit-Action"]
    assert checked.json() == {
        "status": "discontinuity", "checked": len(prefix) + 2,
        "first_discontinuity": len(prefix) + 2,
    }
    assert marker not in checked.text and prior not in checked.text
    async with factory() as db:
        after = list((await db.execute(select(AuditLog.__table__).order_by(AuditLog.id))).all())
        assert before == after
        last = await append_event(db, "after-legacy")
        await db.commit()
        assert last.timestamp >= future + timedelta(microseconds=1)
        tail = await db.get(AuditLog, uuid.UUID(int=3))
        assert tail and last.hash_chain == expected_hash(last, tail.hash_chain)
        assert (await AuditService.verify_chain(db)) == report


@pytest.mark.asyncio
async def test_audit_rejects_stale_transaction_snapshot(
    audit_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    _, factory = audit_env
    async with factory() as db:
        await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        with pytest.raises(RuntimeError, match="READ COMMITTED"):
            await append_event(db, "stale")
        await db.rollback()
    async with factory() as db:
        assert (await AuditService.verify_chain(db)).checked == 0


@pytest.mark.asyncio
async def test_audit_responses_are_private(
    audit_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = audit_env
    path = "/api/v1/audit-logs"
    denied = await client.get(path)
    assert denied.status_code == 401
    login = await client.post(
        "/api/v1/auth/login", json={"email": "head@local", "password": "devpassword"}
    )
    assert login.status_code == 200
    listing = await client.get(path)
    assert listing.status_code == 200 and listing.json()["items"]
    marker = "private-" + uuid.uuid4().hex
    invalid = await client.get(path, params={"actor_id": marker})
    assert invalid.status_code == 422
    assert marker not in invalid.text
    for response in (denied, listing, invalid):
        assert response.headers.get("cache-control") == "no-store"
        assert response.headers.get("x-content-type-options") == "nosniff"
