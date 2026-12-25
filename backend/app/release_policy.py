"""Refuse legacy owner credentials before starting the production API."""

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, text


def verify_storage(db: Connection) -> None:
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    revision = db.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one()
    restricted = db.scalar(
        text("""
        SELECT current_user = 'aegis'
          AND pg_get_userbyid(relowner) = 'aegis_owner'
          AND NOT pg_has_role('aegis_owner', 'MEMBER')
          AND NOT has_schema_privilege('public', 'CREATE')
          AND has_table_privilege(oid, 'SELECT')
          AND has_table_privilege(oid, 'INSERT')
          AND NOT has_table_privilege(oid, 'DELETE, TRUNCATE, TRIGGER')
          AND NOT has_any_column_privilege(oid, 'UPDATE')
          AND NOT has_table_privilege('public.users', 'DELETE, TRUNCATE')
          AND NOT has_column_privilege('public.users', 'id', 'UPDATE')
          AND NOT has_column_privilege('public.users', 'role', 'UPDATE')
        FROM pg_class WHERE oid = 'public.audit_logs'::regclass
    """)
    )
    if not restricted or revision != head:
        raise RuntimeError("Unsafe release schema")


if __name__ == "__main__":
    from app.core.config import get_settings

    try:
        with create_engine(get_settings().DATABASE_URL).connect() as connection:
            verify_storage(connection)
    except Exception:
        raise SystemExit("Release storage check failed. See docs/audit-retention.md.") from None
