"""Allow a head to share reviewed advisory text with project readers."""

import sqlalchemy as sa
from alembic import op

revision = "a5c03ec25ba1"
down_revision = "a4c651e923bd"
branch_labels = None
depends_on = None
TABLE = "ai_recommendations"
CHECK = "ck_ai_recommendation_state"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("approved_at", sa.DateTime(timezone=True)))
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.create_check_constraint(
        CHECK,
        TABLE,
        "(state='pending' AND rejected_at IS NULL AND approved_at IS NULL) OR "
        "(state='approved' AND approved_at IS NOT NULL AND rejected_at IS NULL) OR "
        "(state='rejected' AND rejected_at IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM ai_recommendations WHERE approved_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Refusing to discard advisory approvals';
        END IF;
    END $$""")
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.drop_column(TABLE, "approved_at")
    op.create_check_constraint(
        CHECK,
        TABLE,
        "(state='pending' AND rejected_at IS NULL) OR "
        "(state='rejected' AND rejected_at IS NOT NULL)",
    )
