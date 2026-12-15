import hashlib
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class JobLifecycleBusyError(Exception):
    pass


def job_lifecycle_lock_key(job_id: str) -> int:
    # Generate a stable signed advisory lock key.
    parsed = uuid.UUID(job_id)

    if str(parsed) != job_id:
        raise ValueError("Canonical job UUID required")

    digest = hashlib.sha256(
        b"aegis:supervisor:job-lifecycle:v1:"
        + parsed.bytes
    ).digest()

    return int.from_bytes(
        digest[:8],
        byteorder="big",
        signed=True,
    )


async def acquire_job_lifecycle_lock(
    db: AsyncSession,
    job_id: str,
) -> None:
    # Caller must retain the transaction until work finishes.
    key = job_lifecycle_lock_key(job_id)

    acquired = (
        await db.execute(
            text(
                "SELECT pg_try_advisory_xact_lock("
                "CAST(:lock_key AS bigint))"
            ),
            {"lock_key": key},
        )
    ).scalar_one()

    if acquired is not True:
        raise JobLifecycleBusyError(
            "Another lifecycle operation is in progress"
        )
