"""Project-bound synthetic report imports. No raw document storage."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "d1a674b39e20"
down_revision = "b7d2e91a4c83"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uq_findings_project_id_id", "findings", ["project_id", "id"])
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("parser_version", sa.String(40), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False),
        sa.Column("redaction_version", sa.Integer(), nullable=False),
        sa.Column("warnings", JSONB, nullable=False),
        sa.Column("rejected_lines", JSONB, nullable=False),
        sa.UniqueConstraint(
            "project_id", "source_sha256", "parser_version", name="uq_import_replay"
        ),
        sa.UniqueConstraint("project_id", "id", name="uq_import_project_batch"),
        sa.CheckConstraint("status IN ('parsed','partial')", name="ck_import_status"),
        sa.CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="ck_import_digest"),
        sa.CheckConstraint("synthetic AND redaction_version = 1", name="ck_import_redacted"),
    )
    op.create_index("ix_import_project_time", "import_batches", ["project_id", "created_at", "id"])
    op.create_table(
        "import_observations",
        sa.Column("batch_id", sa.Uuid(), primary_key=True),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), unique=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("evidence", JSONB, nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "batch_id"],
            ["import_batches.project_id", "import_batches.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "finding_id"], ["findings.project_id", "findings.id"]
        ),
        sa.CheckConstraint("ordinal BETWEEN 0 AND 63", name="ck_import_ordinal"),
        sa.CheckConstraint(
            "kind IN ('issue','inventory','review') AND (kind = 'issue') = (finding_id IS NOT NULL)",
            name="ck_import_kind",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(evidence) = 'object' AND evidence - ARRAY["
            "'rule','component','severity','source_index','source_indices','ports','review_required',"
            "'alert_id','plugin_id','confidence','routes','locators','location','source_line',"
            "'tool_version','tool','path','previous_path','start_line','end_line','source_revision',"
            "'ecosystem','name','version','aliases','severity_source','fixed_versions',"
            "'property','observed','expected','category','review_date','valid_until',"
            "'freshness','target_index','port','skipped'] = '{}'::jsonb",
            name="ck_import_evidence",
        ),
    )
    op.execute("""
        CREATE FUNCTION protect_import_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND pg_trigger_depth() > 1 THEN RETURN OLD; END IF;
            RAISE EXCEPTION 'Immutable import history' USING ERRCODE = '23514';
        END $$""")
    for table in ("import_batches", "import_observations"):
        op.execute(
            f"CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION protect_import_history()"
        )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM import_batches) THEN
            RAISE EXCEPTION 'Refusing to discard import history';
        END IF;
    END $$""")
    op.drop_table("import_observations")
    op.drop_table("import_batches")
    op.execute("DROP FUNCTION protect_import_history()")
    op.drop_constraint("uq_findings_project_id_id", "findings", type_="unique")
