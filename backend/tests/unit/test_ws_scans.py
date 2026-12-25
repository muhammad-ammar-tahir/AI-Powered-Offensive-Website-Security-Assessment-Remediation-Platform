import json
import secrets
import uuid
from collections.abc import AsyncIterator, Generator
from datetime import UTC, datetime, timedelta

import pytest
import redis
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.websockets import WebSocketDisconnect

from app.api.v1.routers import ws as ws_router_mod
from app.core.config import get_settings
from app.core.security import hash_session_token, password_hash
from app.db.session import get_db
from app.main import app
from app.models import Base, Project, ScanJob, User, UserSession
from app.models.enums import ProjectStatus, ScanDepth, ScanProfileName, ScanStatus, UserRole
from app.services.scan_state import build_event_envelope, scan_channel


@pytest.fixture
def ws_env(
    test_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[dict[str, str]]:
    database_url = test_database_url
    test_schema = f"test_ws_{uuid.uuid4().hex[:12]}"

    sync_engine = create_engine(database_url)
    with sync_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{test_schema}"'))
    sync_engine.dispose()

    async_engine = create_async_engine(
        database_url,
        execution_options={"schema_translate_map": {None: test_schema}},
    )

    import asyncio

    async def _setup() -> dict[str, str]:
        async with async_engine.begin() as conn:
            await conn.execute(text(f'SET search_path TO "{test_schema}"'))
            await conn.run_sync(Base.metadata.create_all)

        factory = async_sessionmaker(
            bind=async_engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autocommit=False,
            autoflush=False,
        )
        head_token = secrets.token_hex(32)
        dev_token = secrets.token_hex(32)
        async with factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            head = User(
                email="head@local",
                name="Head",
                password_hash=password_hash(secrets.token_hex(24)),
                role=UserRole.HEAD,
                is_active=True,
            )
            dev = User(
                email="dev@local",
                name="Dev",
                password_hash=password_hash(secrets.token_hex(24)),
                role=UserRole.DEVELOPER,
                is_active=True,
            )
            session.add_all([head, dev])
            await session.flush()

            session.add_all(
                [
                    UserSession(
                        user_id=head.id,
                        token_hash=hash_session_token(head_token),
                        expires_at=datetime.now(UTC) + timedelta(hours=1),
                        remember=False,
                    ),
                    UserSession(
                        user_id=dev.id,
                        token_hash=hash_session_token(dev_token),
                        expires_at=datetime.now(UTC) + timedelta(hours=1),
                        remember=False,
                    ),
                ]
            )
            project = Project(
                name="WS Project",
                url="https://ws.example.com",
                environment="staging",
                owner_id=head.id,
                status=ProjectStatus.ACTIVE,
            )
            session.add(project)
            await session.flush()

            job = ScanJob(
                project_id=project.id,
                created_by=head.id,
                depth=ScanDepth.BLACKBOX,
                profile=ScanProfileName.PASSIVE,
                status=ScanStatus.RUNNING,
                stage="recon",
                progress=20,
            )
            session.add(job)
            await session.commit()
            return {
                "schema": test_schema,
                "project_id": str(project.id),
                "dev_id": str(dev.id),
                "job_id": str(job.id),
                "head_token": head_token,
                "dev_token": dev_token,
            }

    ids = asyncio.run(_setup())

    schema_factory = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    class _SchemaSessionCtx:
        def __init__(self) -> None:
            self._ctx = schema_factory()
            self._session: AsyncSession | None = None

        async def __aenter__(self) -> AsyncSession:
            self._session = await self._ctx.__aenter__()
            await self._session.execute(text(f'SET search_path TO "{test_schema}"'))
            return self._session

        async def __aexit__(self, *args: object) -> None:
            await self._ctx.__aexit__(*args)

    async def override_db() -> AsyncIterator[AsyncSession]:
        async with _SchemaSessionCtx() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, override_db)
    monkeypatch.setattr(ws_router_mod, "AsyncSessionLocal", _SchemaSessionCtx)
    get_settings.cache_clear()

    yield ids

    get_settings.cache_clear()
    asyncio.run(async_engine.dispose())
    cleanup_engine = create_engine(database_url)
    with cleanup_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
    cleanup_engine.dispose()


def test_ws_rejects_unauthenticated_and_unauthorized(ws_env: dict[str, str]) -> None:
    job_id = ws_env["job_id"]
    client = TestClient(app)

    with (
        pytest.raises(WebSocketDisconnect) as exc_unauth,
        client.websocket_connect(f"/api/v1/ws/scans/{job_id}"),
    ):
        pass
    assert exc_unauth.value.code == 4401

    client.cookies.set("session", ws_env["dev_token"])
    with (
        pytest.raises(WebSocketDisconnect) as exc_forbidden,
        client.websocket_connect(f"/api/v1/ws/scans/{job_id}"),
    ):
        pass
    assert exc_forbidden.value.code == 4403


def test_ws_relays_redis_events_and_heartbeat(
    ws_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ws_router_mod, "HEARTBEAT_INTERVAL_SECONDS", 0.15)
    monkeypatch.setattr(ws_router_mod, "HEARTBEAT_TIMEOUT_SECONDS", 2.0)

    job_id = ws_env["job_id"]
    client = TestClient(app)
    client.cookies.set("session", ws_env["head_token"])

    r_sync = redis.Redis.from_url(get_settings().REDIS_URL, decode_responses=True)
    try:
        with client.websocket_connect(f"/api/v1/ws/scans/{job_id}") as ws:
            # Wait for ping heartbeat
            ping_msg = ws.receive_json()
            assert ping_msg == {"type": "ping"}
            ws.send_text(json.dumps({"type": "pong"}))

            # Publish a scan.log event to Redis channel
            envelope = build_event_envelope(
                "scan.log",
                {
                    "jobId": job_id,
                    "timestamp": datetime.now(UTC).isoformat(),
                    "scanner": "placeholder",
                    "level": "info",
                    "message": "[placeholder] WS relay check",
                },
            )
            r_sync.publish(scan_channel(job_id), json.dumps(envelope))

            received = None
            for _ in range(10):
                frame = ws.receive_json()
                if frame.get("type") == "scan.log":
                    received = frame
                    break
            assert received is not None
            assert received["payload"]["message"] == "[placeholder] WS relay check"
    finally:
        r_sync.close()


def test_ws_closes_on_heartbeat_silence_timeout(
    ws_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ws_router_mod, "HEARTBEAT_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(ws_router_mod, "HEARTBEAT_TIMEOUT_SECONDS", 0.12)

    job_id = ws_env["job_id"]
    client = TestClient(app)
    client.cookies.set("session", ws_env["head_token"])

    with (
        pytest.raises(WebSocketDisconnect) as exc_timeout,
        client.websocket_connect(f"/api/v1/ws/scans/{job_id}") as ws,
    ):
        while True:
            ws.receive_text()
    assert exc_timeout.value.code == 1001


def test_withdrawn_membership_blocks_rest_frames_and_reconnect(
    ws_env: dict[str, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    from threading import Event
    from unittest.mock import AsyncMock, MagicMock

    from sqlalchemy import delete, insert

    from app.models import ProjectMember

    engine = create_engine(
        get_settings().DATABASE_URL,
        execution_options={"schema_translate_map": {None: ws_env["schema"]}},
    )
    member = uuid.UUID(ws_env["dev_id"])
    with engine.begin() as conn:
        conn.execute(insert(ProjectMember).values(
            project_id=uuid.UUID(ws_env["project_id"]), user_id=member,
        ))

    revoked = Event()
    job = ws_env["job_id"]
    path = f"/api/v1/ws/scans/{job}"
    detail = f"/api/v1/scans/{job}"

    async def next_message(**kwargs: object) -> dict[str, str]:
        while not revoked.is_set():
            await asyncio.sleep(0.01)
        return {"type": "message", "data": json.dumps(build_event_envelope(
            "scan.stage", {"jobId": job, "stage": "must not reach client"},
        ))}

    sub = AsyncMock()
    sub.get_message.side_effect = next_message
    redis_client = MagicMock()
    redis_client.pubsub.return_value = sub
    redis_client.aclose = AsyncMock()
    monkeypatch.setattr("app.api.v1.routers.ws.aioredis.from_url", lambda *a, **kw: redis_client)
    monkeypatch.setattr(ws_router_mod, "HEARTBEAT_INTERVAL_SECONDS", 0.1)
    monkeypatch.setattr(ws_router_mod, "WS_REVALIDATE_INTERVAL_SECONDS", 30)
    client = TestClient(app)
    client.cookies.set("session", ws_env["dev_token"])
    try:
        assert client.get(detail).status_code == 200
        with client.websocket_connect(path) as ws:
            assert ws.receive_json() == {"type": "ping"}
            with engine.begin() as conn:
                conn.execute(delete(ProjectMember).where(ProjectMember.user_id == member))
            revoked.set()
            with pytest.raises(WebSocketDisconnect) as closed:
                for _ in range(20):
                    assert ws.receive_json() == {"type": "ping"}
            assert closed.value.code == 4403
        assert client.get(detail).status_code == 403
        with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(path):
            pass
        assert refused.value.code == 4403
        sub.subscribe.assert_awaited_once()
    finally:
        engine.dispose()
