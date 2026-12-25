"""Scope provider credentials to their owner. Never adopt an unowned key."""

import sqlalchemy as sa
from alembic import op

revision = "a1b7e643fc02"
down_revision = "d4a6f2b50c13"
branch_labels = None
depends_on = None
TABLE = "ai_provider_configs"


def upgrade() -> None:
    op.drop_constraint("ck_ai_provider_configs_single_row", TABLE, type_="check")
    op.add_column(
        TABLE, sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"))
    )
    op.create_unique_constraint("uq_ai_provider_owner", TABLE, ["owner_id"])
    op.execute("UPDATE ai_provider_configs SET enabled=false")
    # A legacy explicit id=1 may not have advanced the SERIAL sequence.
    op.execute("""
        SELECT setval(pg_get_serial_sequence('ai_provider_configs','id'),
                      1, true) WHERE EXISTS (SELECT 1 FROM ai_provider_configs)
    """)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM ai_provider_configs WHERE owner_id IS NOT NULL) THEN
            RAISE EXCEPTION 'Refusing to discard user configurations';
        END IF;
    END $$""")
    op.drop_constraint("uq_ai_provider_owner", TABLE, type_="unique")
    op.drop_column(TABLE, "owner_id")
    op.create_check_constraint("ck_ai_provider_configs_single_row", TABLE, "id = 1")
