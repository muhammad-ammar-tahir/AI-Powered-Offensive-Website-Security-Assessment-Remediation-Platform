"""Opaque evidence references and an audited, one-way purge."""

import sqlalchemy as sa
from alembic import op

revision = "d3b5a4c82f10"
down_revision = "d1a674b39e20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "import_observations",
        sa.Column(
            "evidence_ref", sa.Uuid(), nullable=False, server_default=sa.text("gen_random_uuid()")
        ),
    )
    op.create_unique_constraint("uq_import_evidence_ref", "import_observations", ["evidence_ref"])
    op.add_column("import_observations", sa.Column("expires_at", sa.DateTime(timezone=True)))
    op.add_column("import_observations", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    # Transactional DDL holds the table lock while old rows inherit the original import age.
    op.execute("ALTER TABLE import_observations DISABLE TRIGGER immutable_history")
    op.execute("""UPDATE import_observations o SET expires_at=b.created_at + interval '30 days'
                  FROM import_batches b WHERE b.id=o.batch_id""")
    op.execute("ALTER TABLE import_observations ENABLE TRIGGER immutable_history")
    op.alter_column(
        "import_observations",
        "expires_at",
        nullable=False,
        server_default=sa.text("now() + interval '30 days'"),
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_import_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND pg_trigger_depth() > 1 THEN RETURN OLD; END IF;
            IF TG_TABLE_NAME='import_observations' AND TG_OP='UPDATE' THEN
                IF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL
                   AND NEW.evidence='{}'::jsonb
                   AND (to_jsonb(OLD)-'deleted_at'-'evidence')
                       = (to_jsonb(NEW)-'deleted_at'-'evidence')
                   AND EXISTS (SELECT 1 FROM audit_logs
                     WHERE action='evidence.deleted' AND target=OLD.evidence_ref::text
                     AND details->>'project_id'=OLD.project_id::text AND result='success')
                THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'Immutable import history' USING ERRCODE = '23514';
        END $$""")


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM import_observations) THEN
            RAISE EXCEPTION 'Refusing to discard evidence retention history';
        END IF;
    END $$""")
    op.execute("""CREATE OR REPLACE FUNCTION protect_import_history()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND pg_trigger_depth() > 1 THEN RETURN OLD; END IF;
            RAISE EXCEPTION 'Immutable import history' USING ERRCODE = '23514';
        END $$""")
    for column in ("deleted_at", "expires_at", "evidence_ref"):
        op.drop_column("import_observations", column)
