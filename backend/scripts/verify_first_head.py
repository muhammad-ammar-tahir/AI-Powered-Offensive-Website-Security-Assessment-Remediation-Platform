"""Exercise first-head provisioning on a disposable release schema, without Docker."""

import asyncio
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import create_engine, text

from app.core.security import password_verify
from app.schemas.auth import LoginRequest
from scripts.first_head import transaction
from scripts.verify_audit_release import check, disposable_release


def verify(work: Path) -> None:
    with disposable_release(work) as (url, _):

        def apply(payload: bytes) -> bytes:
            result = subprocess.run(
                [
                    "psql",
                    "-h",
                    str(work),
                    "-X",
                    "-qAt",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-U",
                    "postgres",
                    "-d",
                    "aegis",
                ],
                env={"PATH": "/usr/bin:/bin", "HOME": str(work)},
                input=payload,
                capture_output=True,
                timeout=15,
                check=True,
            )
            return result.stdout.strip()

        identity = uuid4()
        login = LoginRequest(email="Operator@example.invalid", password=secrets.token_hex(24))
        first = transaction(identity, login)
        assert login.password.encode() not in first
        assert apply(first) == b"created"
        engine = create_engine(url)

        def snapshot() -> tuple[object, ...]:
            with engine.connect() as db:
                return tuple(
                    db.execute(
                        text("SELECT id,email,role,is_active,password_hash FROM users")
                    ).one()
                )

        try:
            before = snapshot()
            assert before[:4] == (identity, login.email.lower(), "head", True)
            assert isinstance(before[4], str) and password_verify(login.password, before[4])
            assert apply(first) == b""
            assert apply(transaction(uuid4(), login)) == b""
            assert snapshot() == before
            asyncio.run(check(url, 1))
            print(
                "PASS one active head, bcrypt verification, two no-op retries, "
                "unchanged identity and hash, one valid audit event"
            )
        finally:
            engine.dispose()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="l3_", dir="/tmp") as directory:
        verify(Path(directory))
