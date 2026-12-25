"""Authenticated release data only. Archive values never select objects or commands."""

import asyncio
import base64
import hashlib
import json
import secrets
import sys
from typing import Any
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Base
from app.services.audit import AuditService
from app.services.evidence import safe_fields

MAGIC = b"AEGIS-P3-1\0"
LIMIT = 16 * 1024 * 1024
OMIT = {"sessions", "ai_provider_configs", "scan_artifacts", "finding_evidences", "scan_events"}
TABLES = tuple(t for t in Base.metadata.sorted_tables if t.name not in OMIT)
type Rows = dict[str, list[dict[str, Any]]]


def encode(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def manifest(rows: Rows) -> dict[str, Any]:
    if not isinstance(rows, dict) or set(rows) != {t.name for t in TABLES}:
        raise ValueError
    for table in TABLES:
        if not isinstance(rows[table.name], list):
            raise ValueError
        for row in rows[table.name]:
            if not isinstance(row, dict) or set(row) != set(table.columns.keys()):
                raise ValueError
    for item in rows["import_observations"]:
        if (
            not isinstance(item["evidence"], dict)
            or safe_fields(item["evidence"]) != item["evidence"]
        ):
            raise ValueError
    for report in rows["reports"]:
        if report["artifacts"] is not None or report["frozen"] is not None:
            raise ValueError
    return {
        "version": 1,
        "revision": ScriptDirectory.from_config(Config("alembic.ini")).get_current_head(),
        "redaction": 1,
        "excluded": sorted(OMIT),
        "reports": "references_only",
        "configuration": ["scan_profiles", "authorized_scopes", "projects"],
        "evidence": "import_observations",
        "tables": {
            name: {"count": len(data), "sha256": hashlib.sha256(encode(data)).hexdigest()}
            for name, data in rows.items()
        },
    }


def seal(rows: Rows, key: bytes) -> bytes:
    body = encode({"manifest": manifest(rows), "rows": rows})
    nonce = secrets.token_bytes(12)
    if len(body) + len(MAGIC) + 28 > LIMIT:
        raise ValueError
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, body, MAGIC)


def unpack(blob: bytes, key: bytes) -> Rows:
    if not blob.startswith(MAGIC) or len(blob) > LIMIT:
        raise ValueError
    data = blob[len(MAGIC) :]
    packet = json.loads(AESGCM(key).decrypt(data[:12], data[12:], MAGIC))
    rows: Rows = packet["rows"]
    if set(packet) != {"manifest", "rows"} or encode(packet["manifest"]) != encode(manifest(rows)):
        raise ValueError
    return rows


async def snapshot(db: AsyncSession, *, capture: bool = False) -> Rows:
    await db.execute(text("SET LOCAL TIME ZONE 'UTC'"))
    revision = await db.scalar(text("SELECT version_num FROM public.alembic_version"))
    if revision != ScriptDirectory.from_config(Config("alembic.ini")).get_current_head():
        raise ValueError
    rows: Rows = {}
    remaining = LIMIT
    for table in TABLES:
        # Table and column identifiers come exclusively from the installed ORM.
        order = ",".join(table.primary_key.columns.keys())
        projection = "to_jsonb(t)"
        if table.name == "import_observations" and capture:
            projection = """CASE WHEN t.deleted_at IS NULL AND t.expires_at > now()
                THEN to_jsonb(t) ELSE jsonb_set(to_jsonb(t),'{evidence}','{}'::jsonb) END"""
        if table.name == "reports":
            projection = """(to_jsonb(t) - 'artifacts' - 'frozen') ||
                jsonb_build_object('artifacts',null,'frozen',null,
                    'status','reference_only','formats','[]'::jsonb)"""
        stream = await db.stream(
            text(
                f"SELECT ({projection})::text FROM public.{table.name} t ORDER BY {order}"
            ).execution_options(yield_per=16)
        )
        rows[table.name] = []
        try:
            async for raw in stream.scalars():
                remaining -= len(raw.encode())
                if remaining < 0:
                    raise ValueError
                rows[table.name].append(json.loads(raw))
        finally:
            await stream.close()
    return rows


async def backup(token: str, key: bytes) -> bytes:
    from app.api.dependencies import active_session, require_role
    from app.db.session import AsyncSessionLocal
    from app.models.enums import UserRole

    async with AsyncSessionLocal() as db:
        await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        session = await active_session(db, token)
        if not session:
            raise PermissionError
        actor = await require_role(UserRole.HEAD)(session[1])
        actor_id = actor.id
        blob = seal(await snapshot(db, capture=True), key)
        await db.rollback()
        await AuditService.event(db, actor_id, "maintenance.backup_created", uuid4())
        await db.commit()
        return blob


if __name__ == "__main__":
    try:
        raw = sys.stdin.buffer.read(76)
        if len(raw) != 75:
            raise ValueError
        archive = asyncio.run(backup(raw[32:].decode("ascii"), raw[:32]))
        sys.stdout.buffer.write(base64.b64encode(archive))
    except Exception:
        raise SystemExit("Backup unavailable. Check head session, schema and size.") from None
