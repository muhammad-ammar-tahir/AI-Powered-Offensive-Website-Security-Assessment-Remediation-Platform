"""add execution_mode to scans

Revision ID: 93e710b912f0
Revises: ea990decab85
Create Date: 2026-12-14 04:29:06.145002

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '93e710b912f0'
down_revision: Union[str, Sequence[str], None] = 'ea990decab85'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    scan_execution_mode = postgresql.ENUM(
        'orchestration_test', 'simulation', 'real', name='scan_execution_mode'
    )
    scan_execution_mode.create(op.get_bind(), checkfirst=True)
    op.add_column(
        'scan_jobs',
        sa.Column(
            'execution_mode',
            scan_execution_mode,
            server_default='simulation',
            nullable=False,
        ),
    )
    op.add_column(
        'scan_jobs',
        sa.Column('result_summary', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('scan_jobs', 'result_summary')
    op.drop_column('scan_jobs', 'execution_mode')
    postgresql.ENUM(name='scan_execution_mode').drop(op.get_bind(), checkfirst=True)
