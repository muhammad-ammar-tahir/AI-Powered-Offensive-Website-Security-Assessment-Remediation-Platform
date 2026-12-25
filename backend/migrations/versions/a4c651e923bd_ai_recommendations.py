"""Advisory recommendations scoped to owner and finding revision."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "a4c651e923bd"
down_revision = "a1b7e643fc02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_recommendations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("input_digest", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("rejected_at", sa.DateTime(timezone=True)),
        sa.Column("guidance", JSONB, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "finding_id"], ["findings.project_id", "findings.id"]
        ),
        sa.ForeignKeyConstraint(
            ["finding_id", "revision"],
            ["finding_transitions.finding_id", "finding_transitions.revision"],
        ),
        sa.UniqueConstraint(
            "owner_id",
            "finding_id",
            "revision",
            "provider",
            "model",
            "input_digest",
            "prompt_version",
            name="uq_ai_recommendation_input",
        ),
        sa.CheckConstraint(
            "(state='pending' AND rejected_at IS NULL) OR "
            "(state='rejected' AND rejected_at IS NOT NULL)",
            name="ck_ai_recommendation_state",
        ),
    )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM ai_recommendations) THEN
        RAISE EXCEPTION 'Refusing to discard recommendation history';
        END IF; END $$""")
    op.drop_table("ai_recommendations")
