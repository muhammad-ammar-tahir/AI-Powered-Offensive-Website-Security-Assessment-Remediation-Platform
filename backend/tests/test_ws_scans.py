import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import redis
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.websockets import WebSocketDisconnect

from app.api.v1.routers import ws as ws_router_mod
from app.core.config import get_settings
from app.core.security import hash_session_token, password_hash
from app.main import app
from app.models import Base, Project, ScanJob, User, UserSession
from app.models.enums import ProjectStatus, ScanDepth, ScanProfileName, ScanStatus, UserRole
from app.services.scan_state import build_event_envelope, scan_channel


def _get_test_database_url() -> str:
    env_test_path = Path(__file__).resolve().parent.parent / ".env.test"
    values = dotenv_values(env_test_path)
    url = values.get("DATABASE_URL")
    if not url:
        raise RuntimeError(f"DATABASE_URL must be set in {env_test_path}")
    return url


@pytest.fixture
def ws_env(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[dict[str, str], None, None]:
    database_url = _get_test_database_url()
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
        head_token = "head-ws-token-123"
        dev_token = "dev-ws-token-456"
        async with factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            head = User(
                email="head@local",
                name="Head",
                password_hash=password_hash("devpassword"),
                role=UserRole.HEAD,
                is_active=True,
            )
            dev = User(
                email="dev@local",
                name="Dev",
                password_hash=password_hash("devpassword"),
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

    monkeypatch.setattr(ws_router_mod, "AsyncSessionLocal", _SchemaSessionCtx)
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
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

    r_sync = redis.Redis.from_url("redis://127.0.0.1:6379/0", decode_responses=True)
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
