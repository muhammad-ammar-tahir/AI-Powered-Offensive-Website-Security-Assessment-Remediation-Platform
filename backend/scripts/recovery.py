"""Restore only to a freshly initialized private PostgreSQL cluster."""

import asyncio
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from tempfile import mkdtemp

from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.services.audit import AuditService
from app.services.backup import LIMIT, TABLES, Rows, encode, manifest, snapshot, unpack
from scripts.verify_audit_release import disposable_release


async def load(url: URL, rows: Rows) -> int:
    engine = create_async_engine(url.set(username="postgres"))
    try:
        async with AsyncSession(engine) as db, db.begin():
            await db.execute(text("SET LOCAL ROLE aegis_owner"))
            for table in TABLES:
                if rows[table.name]:
                    await db.execute(
                        text(
                            f"INSERT INTO public.{table.name} SELECT * FROM "
                            f"jsonb_populate_recordset(NULL::public.{table.name}, "
                            "CAST(:rows AS jsonb))"
                        ),
                        {"rows": encode(rows[table.name]).decode()},
                    )
            if manifest(await snapshot(db)) != manifest(rows):
                raise ValueError("Checksum mismatch")
            audit = await AuditService.verify_chain(db)
            if audit.status != "valid":
                raise ValueError("Audit discontinuity")
            return int(
                await db.scalar(
                    text("""
                SELECT count(*) FROM import_observations o
                JOIN import_batches b ON (b.id,b.project_id)=(o.batch_id,o.project_id)
                WHERE o.evidence_ref IS NOT NULL
            """)
                )
                or 0
            )
    finally:
        await engine.dispose()


def recover(blob: bytes, key: bytes, mode: str) -> dict[str, object]:
    start = time.monotonic()
    rows = unpack(blob, key)
    info: dict[str, object] = {
        "mode": mode,
        "sha256": hashlib.sha256(blob).hexdigest(),
        "manifest": manifest(rows),
    }
    if mode == "dry-run":
        return info
    if mode not in {"drill", "keep"} or shutil.disk_usage("/tmp").free < 256 * 1024**2:
        raise ValueError
    work = Path(mkdtemp(prefix="aegis_restore_", dir="/tmp"))
    try:
        with disposable_release(work) as (url, _):
            links = asyncio.run(load(url, rows))
            if links != len(rows["import_observations"]):
                raise ValueError
            info.update(evidence_links=links, audit="valid", checksums="matched")
        if mode == "keep":
            info["stopped_cluster"] = str(work / "data")
    finally:
        if "stopped_cluster" not in info and not (work / "data/postmaster.pid").exists():
            shutil.rmtree(work)
    info["seconds"] = round(time.monotonic() - start, 3)
    return info


if __name__ == "__main__":
    try:
        key = sys.stdin.buffer.read(32)
        print(json.dumps(recover(sys.stdin.buffer.read(LIMIT + 1), key, sys.argv[1])))
    except Exception:
        raise SystemExit(
            "Recovery failed. Check archive, key, PostgreSQL tools and space."
        ) from None
