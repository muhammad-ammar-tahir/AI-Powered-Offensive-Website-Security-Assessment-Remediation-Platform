"""Append-only finding transitions linked to audit events."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ENUM

revision = "d4a6f2b50c13"
down_revision = "d3b5a4c82f10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    status = ENUM(name="finding_status", create_type=False)
    op.add_column(
        "findings", sa.Column("status_revision", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("findings", sa.Column("risk_expires_at", sa.DateTime(timezone=True)))
    op.create_table(
        "finding_transitions",
        sa.Column("finding_id", sa.Uuid(), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column(
            "audit_id", sa.Uuid(), sa.ForeignKey("audit_logs.id"), unique=True, nullable=False
        ),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("from_status", status, nullable=False),
        sa.Column("to_status", status, nullable=False),
        sa.Column("confidence", ENUM(name="confidence", create_type=False), nullable=False),
        sa.Column("rationale", sa.String(64), nullable=False),
        sa.Column("affected_version", sa.String(128)),
        sa.Column("reviewed", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["project_id", "finding_id"], ["findings.project_id", "findings.id"]
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "batch_id"], ["import_batches.project_id", "import_batches.id"]
        ),
        sa.CheckConstraint(
            "revision > 0 AND from_status <> to_status", name="ck_finding_transition"
        ),
        sa.CheckConstraint(
            "(to_status = 'accepted_risk') = (expires_at IS NOT NULL)", name="ck_risk_deadline"
        ),
        sa.CheckConstraint("reviewed OR to_status = 'open'", name="ck_review_required"),
    )
    op.execute("""
        CREATE FUNCTION protect_finding_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_TABLE_NAME='findings' THEN
            IF NEW.status_revision=OLD.status_revision+1 AND EXISTS (
              SELECT 1 FROM finding_transitions t JOIN audit_logs a ON a.id=t.audit_id
              WHERE t.finding_id=OLD.id AND t.revision=NEW.status_revision
                AND t.from_status=OLD.status AND t.to_status=NEW.status
                AND t.expires_at IS NOT DISTINCT FROM NEW.risk_expires_at
                AND t.confidence=NEW.confidence AND t.timestamp=a.timestamp
                AND a.actor_id IS NOT DISTINCT FROM t.actor_id AND a.target=OLD.id::text
                AND a.action='finding.status_changed' AND a.result='success'
            ) THEN RETURN NEW; END IF;
          END IF;
          RAISE EXCEPTION 'Finding history is append only' USING ERRCODE='23514';
        END $$""")
    op.execute("""CREATE TRIGGER immutable_finding_history
        BEFORE UPDATE OR DELETE ON finding_transitions
        FOR EACH ROW EXECUTE FUNCTION protect_finding_history()""")
    op.execute("""CREATE TRIGGER require_finding_history
        BEFORE UPDATE OF status,status_revision,risk_expires_at,regressed ON findings
        FOR EACH ROW EXECUTE FUNCTION protect_finding_history()""")


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM finding_transitions) THEN
            RAISE EXCEPTION 'Refusing to discard finding history';
        END IF;
    END $$""")
    op.execute("DROP TRIGGER require_finding_history ON findings")
    op.drop_table("finding_transitions")
    op.execute("DROP FUNCTION protect_finding_history()")
    op.drop_column("findings", "risk_expires_at")
    op.drop_column("findings", "status_revision")
