"""Retain legacy task rows and version new assignments."""

import sqlalchemy as sa
from alembic import op

revision = "c32bb1a980dc"
down_revision = "b21ad946af12"
branch_labels = None
depends_on = None
TABLE = "remediation_tasks"


def upgrade() -> None:
    for key in ("progress", "revision"):
        op.add_column(TABLE, sa.Column(key, sa.Integer(), nullable=False, server_default="0"))
    op.add_column(TABLE, sa.Column("due_date", sa.Date()))
    op.add_column(
        TABLE,
        sa.Column(
            "membership_id", sa.Uuid(), sa.ForeignKey("project_members.id", ondelete="SET NULL")
        ),
    )
    op.create_index(
        "uq_current_remediation",
        TABLE,
        ["finding_id"],
        unique=True,
        postgresql_where=sa.text("revision > 0"),
    )
    op.create_check_constraint(
        "ck_remediation_progress", TABLE, "revision >= 0 AND progress BETWEEN 0 AND 100"
    )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM remediation_tasks WHERE revision > 0) THEN
            RAISE EXCEPTION 'Refusing to discard remediation history';
        END IF;
    END $$""")
    op.drop_constraint("ck_remediation_progress", TABLE, type_="check")
    op.drop_index("uq_current_remediation", table_name=TABLE)
    for key in ("membership_id", "due_date", "revision", "progress"):
        op.drop_column(TABLE, key)
