"""P2. Private Unix socket, disposable data directory and generated inputs only."""

import asyncio
import os
import secrets
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.release_policy import verify_storage

ROOT = Path(__file__).resolve().parents[1]


async def check(url: URL, expected: int, append: bool = False) -> None:
    from app.services.audit import AuditService

    engine = create_async_engine(url)
    try:
        async with AsyncSession(engine) as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            result = await AuditService.verify_chain(db)
            assert result.checked == expected and result.status == "valid"
            await db.rollback()
            if append:
                await AuditService.event(db, None, "maintenance.restore_checked", uuid4())
                await db.commit()
    finally:
        await engine.dispose()


async def incident(url: URL, canary: str) -> None:
    from fastapi import Response

    from app.api.v1.routers.audit_logs import verify_audit_chain

    engine = create_async_engine(url)
    try:
        async with AsyncSession(engine) as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            response = Response()
            result = await verify_audit_chain(response, db)
            assert result.first_discontinuity == 1 and result.status == "discontinuity"
            assert "Preserve database" in response.headers["X-Audit-Action"]
            assert canary not in result.model_dump_json() + str(response.headers)
            assert (
                await db.scalar(text("SELECT target FROM audit_logs ORDER BY timestamp LIMIT 1"))
                == canary
            )
    finally:
        await engine.dispose()


async def role_fixture(url: URL) -> None:
    from app.models import User
    from app.models.enums import UserRole
    from scripts.role_maintenance import change_role

    engine = create_async_engine(url.set(username="postgres"))
    uid = uuid4()
    try:
        async with AsyncSession(engine) as db:
            await db.execute(text("SET LOCAL ROLE aegis_owner"))
            db.add(
                User(
                    id=uid,
                    name="Fixture",
                    email="synthetic@example.invalid",
                    role=UserRole.DEVELOPER,
                    password_hash="disabled",
                )
            )
            await db.commit()
            await change_role(db, uid, UserRole.HEAD)
            await db.rollback()
            assert await db.scalar(text("SELECT role FROM users")) == "developer"
            assert await db.scalar(text("SELECT count(*) FROM audit_logs")) == 0
            await change_role(db, uid, UserRole.HEAD)
            await db.commit()
            await change_role(db, uid, UserRole.HEAD)
            await db.commit()
            assert await db.scalar(text("SELECT role FROM users")) == "head"
            assert await db.scalar(text("SELECT action FROM audit_logs")) == "role.changed.head"
    finally:
        await engine.dispose()


@contextmanager
def disposable_release(work: Path) -> Iterator[tuple[URL, Callable[..., bytes]]]:
    """Private socket and trusted schema shared by audit and backup drills."""
    if work.parent != Path("/tmp") or not work.name.replace("_", "").isalnum():
        raise ValueError("Expected generated temporary directory")
    pg = Path(subprocess.check_output(["pg_config", "--bindir"], text=True).strip())
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(work),
        PGHOST=str(work),
        PGUSER="postgres",
        PGDATABASE="postgres",
        PGDATA=str(work / "data"),
        LC_ALL="C.UTF-8",
        AEGIS_DB_PASSWORD=secrets.token_hex(32),
    )

    def run(tool: str, *args: str) -> bytes:
        result = subprocess.run(
            [str(pg / tool), *args], env=env, cwd=work, capture_output=True, timeout=45
        )
        if result.returncode:
            raise RuntimeError(f"Failed {tool} (exit {result.returncode})")
        return result.stdout

    generated = dict(
        APP_ENV="test",
        DATABASE_URL="postgresql+psycopg://offline/aegis",
        SERVICE_AUTH_SECRET=secrets.token_hex(32),
    )
    os.environ.update(generated)
    schema = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=ROOT,
        env=generated,
        timeout=45,
        capture_output=True,
        check=True,
    )
    (work / "schema.sql.inc").write_bytes(schema.stdout)
    for f in ("release-init.sql", "grants.sql.inc"):
        shutil.copyfile(ROOT / f, work / f)
    run("initdb", "-U", "postgres", "--auth-local=trust", "--auth-host=reject")
    with (work / "data/postgresql.conf").open("a") as config:
        config.write(f"\nlisten_addresses=''\nunix_socket_directories='{work}'\n")
        config.write("unix_socket_permissions=0700\n")
    run(
        "pg_ctl",
        "-w",
        "-t",
        "25",
        "-l",
        str(work / "log"),
        "-o",
        f"-k {work} -c listen_addresses='' -c unix_socket_permissions=0700",
        "start",
    )
    try:
        run("createdb", "aegis")
        run("psql", "-X", "-d", "aegis", "-f", "release-init.sql")
        url = URL.create(
            "postgresql+psycopg", username="aegis", database="aegis", query={"host": str(work)}
        )
        engine = create_engine(url)
        with engine.connect() as db:
            verify_storage(db)
            assert db.scalar(
                text("SELECT has_sequence_privilege('ai_provider_configs_id_seq', 'USAGE')")
            ), "Missing configuration sequence privilege"
        engine.dispose()
        yield url, run
    finally:
        run("pg_ctl", "-w", "-t", "25", "-m", "fast", "stop")


def verify(work: Path) -> None:
    with disposable_release(work) as (url, run):
        print("PASS release schema, ownership and runtime preflight")
        asyncio.run(check(url, 0))
        asyncio.run(role_fixture(url))
        asyncio.run(check(url, 1))
        print("PASS atomic role change, rollback and idempotent replay")
        run("pg_ctl", "-w", "-t", "25", "-l", str(work / "log"), "restart")
        asyncio.run(check(url, 1, True))
        print("PASS restart and append")
        run("pg_dump", "-Fc", "-d", "aegis", "-f", "copy.dump")
        run("createdb", "restored")
        run("pg_restore", "--exit-on-error", "-d", "restored", "copy.dump")
        copy = url.set(database="restored")
        asyncio.run(check(copy, 2, True))
        asyncio.run(check(copy, 3))
        for target in (url, copy):
            engine = create_engine(target)
            with engine.connect() as db:
                verify_storage(db)
                for sql in (
                    "UPDATE audit_logs SET target='changed'",
                    "DELETE FROM audit_logs",
                    "TRUNCATE audit_logs CASCADE",
                    "ALTER TABLE audit_logs DISABLE TRIGGER ALL",
                    "DELETE FROM users",
                    "UPDATE users SET role='head'",
                    "SET ROLE aegis_owner",
                ):
                    try:
                        db.execute(text(sql))
                    except ProgrammingError as error:
                        assert getattr(error.orig, "sqlstate", None) == "42501"
                    else:
                        raise AssertionError("Unsafe release permissions")
                    finally:
                        db.rollback()
            engine.dispose()
        print("PASS restored chain, append and 7 denials on each database")
        # Damage only the restored disposable copy, retaining the original for comparison.
        canary = secrets.token_hex(16)
        owner = create_engine(copy.set(username="postgres"))
        with owner.begin() as db:
            db.execute(text("SET LOCAL ROLE aegis_owner"))
            try:
                verify_storage(db)
            except RuntimeError as exc:
                assert str(exc) == "Unsafe release schema"
            else:
                raise AssertionError("Owner must fail API preflight")
            db.execute(
                text("UPDATE audit_logs SET target=:value WHERE action='role.changed.head'"),
                {"value": canary},
            )
        owner.dispose()
        asyncio.run(incident(copy, canary))
        asyncio.run(check(url, 2))
        print("PASS first discontinuity at 1, safe diagnostic, original still valid")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="p2_", dir="/tmp") as directory:
        verify(Path(directory))
