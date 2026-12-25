"""Generate a single owner transaction for the private first-run pipe only."""

import json
import sys
from datetime import UTC, datetime
from uuid import UUID, uuid4

from psycopg import sql

from app.core.security import password_hash
from app.models.enums import AuditResult
from app.schemas.auth import LoginRequest
from app.services.audit import compute_audit_hash


def transaction(identity: UUID, login: LoginRequest) -> bytes:
    now = datetime.now(UTC)
    digest = compute_audit_hash(
        prev_hash="GENESIS",
        timestamp=now,
        actor_id=None,
        actor_email="maintenance",
        action="account.initial_head",
        target=str(identity),
        ip="withheld",
        result=AuditResult.SUCCESS,
        details=None,
    )
    # No API write grants. Serialize even against a second operator and never
    # append a genesis event to pre-existing history.
    statement = sql.SQL("""
        BEGIN;
        SET LOCAL ROLE aegis_owner;
        SET LOCAL lock_timeout = '5s';
        LOCK TABLE public.users, public.audit_logs IN EXCLUSIVE MODE;
        WITH created AS (
          INSERT INTO public.users (id, name, email, password_hash, role, is_active)
          SELECT {}, 'Administrator', {}, {}, 'head', true
          WHERE NOT EXISTS (SELECT FROM public.users)
            AND NOT EXISTS (SELECT FROM public.audit_logs)
          RETURNING id
        )
        INSERT INTO public.audit_logs
          (id, timestamp, actor_email, action, target, ip, result, hash_chain)
        SELECT {}, {}, 'maintenance', 'account.initial_head', id::text,
               'withheld', 'success', {} FROM created RETURNING 'created';
        COMMIT;
    """).format(identity, login.email.lower(), password_hash(login.password), uuid4(), now, digest)
    return statement.as_bytes()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--check"]:
            sys.exit(0 if sys.version_info[:2] == (3, 14) else 1)
        if sys.stdin.isatty() or sys.stdout.isatty():
            sys.exit(1)
        data = json.loads(sys.stdin.buffer.read(4096))
        sys.stdout.buffer.write(transaction(UUID(data["id"]), LoginRequest(**data["login"])))
    except Exception:
        sys.exit("First account input rejected.")
