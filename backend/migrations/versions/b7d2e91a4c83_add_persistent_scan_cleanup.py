"""Add persistent scan cleanup tracking.

Revision ID: b7d2e91a4c83
Revises: 93e710b912f0
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "b7d2e91a4c83"
down_revision = "93e710b912f0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scan_cleanup_tasks",
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "container_id",
            sa.String(120),
            nullable=True,
        ),
        sa.Column(
            "status",
            sa.String(24),
            nullable=False,
            server_default="awaiting_terminal",
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "last_error",
            sa.String(500),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.CheckConstraint(
            "status IN ('awaiting_terminal', 'pending', 'completed')",
            name="ck_scan_cleanup_tasks_status",
        ),
        sa.CheckConstraint(
            "attempts >= 0",
            name="ck_scan_cleanup_tasks_attempts",
        ),
    )

    op.create_index(
        "ix_scan_cleanup_tasks_status_next_attempt",
        "scan_cleanup_tasks",
        ["status", "next_attempt_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_scan_cleanup_tasks_status_next_attempt",
        table_name="scan_cleanup_tasks",
    )

    op.drop_table("scan_cleanup_tasks")
