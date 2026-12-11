import asyncio
import contextlib
import json
import time
import uuid
from datetime import UTC, datetime

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_session_token
from app.db.session import AsyncSessionLocal
from app.models import Project, ProjectMember, ScanJob, User, UserSession
from app.models.enums import UserRole
from app.services.scan_state import scan_channel

router = APIRouter(tags=["ws"])

HEARTBEAT_INTERVAL_SECONDS = 20.0
HEARTBEAT_TIMEOUT_SECONDS = 60.0


async def _authenticate_ws_user(db: AsyncSession, raw_token: str | None) -> User | None:
    if not raw_token:
        return None
    token_hash = hash_session_token(raw_token)
    now = datetime.now(UTC)
    stmt = (
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            User.is_active.is_(True),
        )
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def _user_has_project_access(
    db: AsyncSession,
    user: User,
    project_id: uuid.UUID,
) -> bool:
    if user.role == UserRole.HEAD:
        return True
    owner_match = (
        await db.execute(
            select(Project.id).where(Project.id == project_id, Project.owner_id == user.id)
        )
    ).scalar_one_or_none()
    if owner_match is not None:
        return True
    member_match = (
        await db.execute(
            select(ProjectMember.id).where(
                ProjectMember.project_id == project_id,
                ProjectMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    return member_match is not None


async def get_ws_session_factory() -> type[AsyncSession] | object:
    """Indirection for testability (returns AsyncSessionLocal by default)."""
    return AsyncSessionLocal


@router.websocket("/ws/scans/{job_id}")
async def scan_events_ws(websocket: WebSocket, job_id: uuid.UUID) -> None:
    """Stream real-time scan events from Redis pub/sub channel scan:{job_id}."""
    settings = get_settings()
    raw_token = websocket.cookies.get(settings.SESSION_COOKIE_NAME)

    session_factory = AsyncSessionLocal
    # Allow test override via app.dependency_overrides or monkeypatching AsyncSessionLocal
    async with session_factory() as db:
        user = await _authenticate_ws_user(db, raw_token)
        if user is None:
            await websocket.close(code=4401, reason="Not authenticated")
            return

        job = (
            await db.execute(select(ScanJob).where(ScanJob.id == job_id))
        ).scalar_one_or_none()
        if job is None:
            await websocket.close(code=4404, reason="Scan job not found")
            return

        if not await _user_has_project_access(db, user, job.project_id):
            await websocket.close(code=4403, reason="Forbidden")
            return

    await websocket.accept()

    channel = scan_channel(job_id)
    redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(channel)

    last_activity = {"ts": time.monotonic()}

    async def _relay_redis() -> None:
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
            if msg is not None and msg.get("type") == "message":
                await websocket.send_text(str(msg["data"]))
            await asyncio.sleep(0.05)

    async def _receive_client() -> None:
        while True:
            raw = await websocket.receive_text()
            last_activity["ts"] = time.monotonic()
            with contextlib.suppress(Exception):
                data = json.loads(raw)
                if isinstance(data, dict) and data.get("type") == "pong":
                    continue

    async def _heartbeat_loop() -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
            if time.monotonic() - last_activity["ts"] >= HEARTBEAT_TIMEOUT_SECONDS:
                await websocket.close(code=1001, reason="Heartbeat timeout")
                return
            await websocket.send_text(json.dumps({"type": "ping"}))

    tasks = [
        asyncio.create_task(_relay_redis()),
        asyncio.create_task(_receive_client()),
        asyncio.create_task(_heartbeat_loop()),
    ]
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if exc is not None and not isinstance(exc, WebSocketDisconnect):
                raise exc
    except WebSocketDisconnect:
        pass
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        with contextlib.suppress(Exception):
            await redis_client.aclose()

