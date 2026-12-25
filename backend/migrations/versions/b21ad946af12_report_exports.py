"""Project-scoped export requests and expiring inline artifacts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "b21ad946af12"
down_revision = "a5c03ec25ba1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, kind in (
        ("request_key", sa.Uuid()),
        ("attempt", sa.Uuid()),
        ("expires_at", sa.DateTime(timezone=True)),
        ("frozen", sa.LargeBinary()),
        ("artifacts", JSONB()),
    ):
        op.add_column("reports", sa.Column(name, kind))
    op.create_unique_constraint("uq_report_request", "reports", ["project_id", "request_key"])
    op.create_index("ix_reports_expires_at", "reports", ["expires_at"])


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM reports WHERE request_key IS NOT NULL) THEN
            RAISE EXCEPTION 'Refusing to discard export records';
        END IF;
    END $$""")
    op.drop_index("ix_reports_expires_at", table_name="reports")
    op.drop_constraint("uq_report_request", "reports", type_="unique")
    for name in ("artifacts", "frozen", "expires_at", "attempt", "request_key"):
        op.drop_column("reports", name)
