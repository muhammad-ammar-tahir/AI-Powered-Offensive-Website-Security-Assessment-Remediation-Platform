"""Explicitly invoked by scripts.verify_test --b2 in a new tmpfs cluster only."""

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from app.models import Base

HEAD = "c32bb1a980dc"
D3 = "d3b5a4c82f10"
D1 = "d1a674b39e20"
PRIOR = "b7d2e91a4c83"
PREVIOUS = "93e710b912f0"
LEGACY = "ea990decab85"
CLEANUP = "scan_cleanup_tasks"


def test_revision_chain() -> None:
    scripts = ScriptDirectory.from_config(Config("alembic.ini"))
    assert Path(scripts.dir).resolve() == Path("migrations").resolve()
    assert scripts.get_heads() == [HEAD]
    assert [rev.revision for rev in scripts.walk_revisions()] == [
        HEAD,
        "b21ad946af12",
        "a5c03ec25ba1",
        "a4c651e923bd",
        "a1b7e643fc02",
        "d4a6f2b50c13",
        D3,
        D1,
        PRIOR,
        PREVIOUS,
        LEGACY,
        "46c86d035b3f",
        "da52fc1eac33",
        "6523b70dd6fd",
        "8fa9f45e2779",
        "c6d8b762ff46",
    ]


@pytest.fixture
def db(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, test_database_url: str
) -> Iterator[Connection]:
    schema = request.param
    assert schema in {"b2_fresh", "b2_upgrade", "b2_rollback"}
    monkeypatch.setenv("PGOPTIONS", f"-c role=b2_owner -c search_path={schema}")
    engine = create_engine(test_database_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            identity = conn.exec_driver_sql(
                "SELECT current_database(), session_user, current_user, current_schema(), "
                "current_setting('is_superuser')"
            ).one()
            assert tuple(identity) == ("aegis_test", "security_test", "b2_owner", schema, "off")
            assert not inspect(conn).get_table_names()
            yield conn
    finally:
        engine.dispose()


def verify_head(db: Connection) -> None:
    assert db.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == HEAD
    inspector = inspect(db)
    assert set(inspector.get_table_names()) == {*Base.metadata.tables, "alembic_version"}
    assert inspector.get_pk_constraint(CLEANUP)["constrained_columns"] == ["job_id"]
    assert not inspector.get_foreign_keys(CLEANUP)
    assert {c["name"] for c in inspector.get_check_constraints(CLEANUP)} == {
        "ck_scan_cleanup_tasks_status",
        "ck_scan_cleanup_tasks_attempts",
    }
    indexes = {i["name"]: i["column_names"] for i in inspector.get_indexes(CLEANUP)}
    assert indexes["ix_scan_cleanup_tasks_status_next_attempt"] == ["status", "next_attempt_at"]
    cols = {col["name"]: col for col in inspector.get_columns("scan_jobs")}
    assert not cols["execution_mode"]["nullable"]
    assert "simulation" in str(cols["execution_mode"]["default"])
    assert cols["result_summary"]["nullable"] and str(cols["result_summary"]["type"]) == "JSONB"


@pytest.mark.parametrize("db", ["b2_fresh"], indirect=True)
def test_fresh_install_and_metadata(db: Connection) -> None:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    verify_head(db)
    command.check(cfg)
    command.downgrade(cfg, "d4a6f2b50c13")
    db.exec_driver_sql(
        "INSERT INTO ai_provider_configs (id,provider,enabled,redaction_policy) "
        "VALUES (1,'gemini',true,'[]')"
    )
    command.upgrade(cfg, "head")
    assert db.exec_driver_sql("SELECT owner_id,enabled FROM ai_provider_configs").one() == (
        None,
        False,
    )
    command.downgrade(cfg, D1)
    command.upgrade(cfg, "head")
    verify_head(db)


def snapshot(db: Connection) -> list[object]:
    return [
        db.exec_driver_sql(f"SELECT to_jsonb(t) FROM {table} AS t ORDER BY id").scalars().all()
        for table in ("users", "projects", "scan_jobs", "scan_events")
    ]


@pytest.mark.parametrize("db", ["b2_upgrade", "b2_rollback"], indirect=True)
def test_retained_upgrade(db: Connection) -> None:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, LEGACY)
    owner, project, job = uuid4(), uuid4(), uuid4()
    db.execute(
        text(
            "INSERT INTO users (id,email,name,password_hash,role,is_active) "
            "VALUES (:owner,'fixture@example.test','Fixture','disabled','head',false)"
        ),
        {"owner": owner},
    )
    db.execute(
        text(
            "INSERT INTO projects (id,name,url,environment,owner_id,status) "
            "VALUES (:id,'Fixture','https://fixture.invalid','staging',:owner,'active')"
        ),
        {"id": project, "owner": owner},
    )
    db.execute(
        text(
            "INSERT INTO scan_jobs (id,project_id,created_by,depth,profile,status,stage,progress,"
            "modules,config_snapshot) "
            "VALUES (:job,:project,:owner,'blackbox','passive','completed',"
            """'finished',100,'["fixture"]','{"retained": true}')"""
        ),
        {"job": job, "project": project, "owner": owner},
    )
    db.execute(
        text(
            "INSERT INTO scan_events (id,job_id,scanner,level,message) "
            "VALUES (gen_random_uuid(),:job,'fixture','info','retained')"
        ),
        {"job": job},
    )
    before = snapshot(db)
    command.upgrade(cfg, PREVIOUS)
    assert db.exec_driver_sql("SELECT execution_mode, result_summary FROM scan_jobs").one() == (
        "simulation",
        None,
    )
    assert snapshot(db)[:2] == before[:2]
    assert snapshot(db)[3] == before[3]
    assert (
        db.exec_driver_sql(
            "SELECT to_jsonb(t) - 'execution_mode' - 'result_summary' FROM scan_jobs t"
        )
        .scalars()
        .all()
        == before[2]
    )
    db.exec_driver_sql("""UPDATE scan_jobs SET result_summary='{"offline":{"count":2}}'""")
    previous = snapshot(db)
    assert not inspect(db).has_table(CLEANUP)
    command.upgrade(cfg, PRIOR)
    assert not inspect(db).has_table("import_batches")
    assert snapshot(db) == previous
    other, legacy_finding = uuid4(), uuid4()
    db.execute(
        text(
            "INSERT INTO projects (id,name,url,environment,owner_id,status) "
            "VALUES (:id,'Other','https://other.invalid','staging',:owner,'active')"
        ),
        {"id": other, "owner": owner},
    )
    db.execute(
        text(
            "INSERT INTO findings (id,project_id,title,severity,status,confidence,component,"
            "scanner,regressed) VALUES (:id,:project,'Prior fixture','low','open','potential',"
            "'api','fixture',false)"
        ),
        {"id": legacy_finding, "project": other},
    )
    prior_row = db.exec_driver_sql("SELECT to_jsonb(f) FROM findings f").scalar_one()
    previous = snapshot(db)
    command.upgrade(cfg, D1)
    if db.exec_driver_sql("SELECT current_schema()").scalar_one() == "b2_upgrade":
        db.execute(
            text(
                "INSERT INTO import_batches (id,project_id,actor_id,created_at,"
                "source,source_sha256,"
                "parser_version,status,synthetic,redaction_version,warnings,rejected_lines) VALUES "
                "(:id,:project,:actor,now()-interval '31 days','nmap_xml',repeat('b',64),"
                "'nmap-xml/1.0','parsed',true,1,'[]','[]')"
            ),
            {"id": job, "project": project, "actor": owner},
        )
        db.execute(
            text(
                "INSERT INTO import_observations (batch_id,ordinal,project_id,kind,evidence) "
                "VALUES (:id,0,:project,'inventory','{}')"
            ),
            {"id": job, "project": project},
        )
    command.upgrade(cfg, "head")
    verify_head(db)
    assert snapshot(db) == previous

    if db.exec_driver_sql("SELECT current_schema()").scalar_one() == "b2_rollback":
        # Roll back only empty import and cleanup tables in this disposable copy.
        assert db.exec_driver_sql("SELECT count(*) FROM scan_cleanup_tasks").scalar_one() == 0
        command.downgrade(cfg, PREVIOUS)
        assert not inspect(db).has_table(CLEANUP)
        assert (
            db.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == PREVIOUS
        )
        assert snapshot(db) == previous
        command.upgrade(cfg, "head")
    else:
        insert = text("INSERT INTO scan_cleanup_tasks (job_id) VALUES (:job)")
        db.execute(insert, {"job": job})
        assert db.exec_driver_sql("SELECT status, attempts FROM scan_cleanup_tasks").one() == (
            "awaiting_terminal",
            0,
        )
        with pytest.raises(IntegrityError):
            db.execute(insert, {"job": job})
        for assignment in ("attempts = -1", "status = 'unknown'"):
            with pytest.raises(IntegrityError):
                db.exec_driver_sql(f"UPDATE scan_cleanup_tasks SET {assignment}")
        db.exec_driver_sql("UPDATE scan_cleanup_tasks SET status='pending', attempts=2")
    tasks = db.exec_driver_sql("SELECT * FROM scan_cleanup_tasks").all()
    command.upgrade(cfg, "head")
    verify_head(db)
    assert snapshot(db) == previous
    assert db.exec_driver_sql("SELECT * FROM scan_cleanup_tasks").all() == tasks

    assert db.exec_driver_sql("SELECT to_jsonb(f) FROM findings f").scalar_one() == {
        **prior_row,
        "status_revision": 0,
        "risk_expires_at": None,
    }
    batch = uuid4()
    db.execute(
        text(
            "INSERT INTO import_batches (id,project_id,actor_id,source,source_sha256,"
            "parser_version,"
            "status,synthetic,redaction_version,warnings,rejected_lines) VALUES "
            "(:id,:project,:actor,'local_json_fixture',repeat('a',64),'fixture-json/1.0',"
            "'parsed',true,1,'[]','[]')"
        ),
        {"id": batch, "project": project, "actor": owner},
    )
    with pytest.raises(IntegrityError) as foreign:
        db.execute(
            text(
                "INSERT INTO import_observations "
                "(batch_id,ordinal,project_id,kind,finding_id,evidence) "
                "VALUES (:batch,0,:project,'issue',:finding,'{}')"
            ),
            {"batch": batch, "project": project, "finding": legacy_finding},
        )
    assert getattr(foreign.value.orig, "sqlstate", None) == "23503"
    observation = text(
        "INSERT INTO import_observations (batch_id,ordinal,project_id,kind,evidence) "
        "VALUES (:id,0,:project,'inventory',CAST(:data AS jsonb))"
    )
    with pytest.raises(IntegrityError):
        db.execute(observation, {"id": batch, "project": project, "data": '{"raw":"withheld"}'})
    db.execute(observation, {"id": batch, "project": project, "data": '{"ports":[443]}'})
    for table in ("import_batches", "import_observations"):
        with pytest.raises(IntegrityError):
            db.exec_driver_sql(f"UPDATE {table} SET project_id=project_id")
        with pytest.raises(IntegrityError):
            db.exec_driver_sql(f"DELETE FROM {table}")
    with pytest.raises(IntegrityError):
        db.exec_driver_sql("UPDATE import_observations SET evidence='{}',deleted_at=now()")
    assert db.exec_driver_sql(
        "SELECT bool_and(o.evidence_ref IS NOT NULL AND "
        "abs(extract(epoch FROM o.expires_at-b.created_at)-2592000)<60) "
        "FROM import_observations o JOIN import_batches b ON o.batch_id=b.id"
    ).scalar_one()
    with pytest.raises(IntegrityError):
        db.exec_driver_sql("UPDATE findings SET status='fixed'")
    audit, source = uuid4(), uuid4()
    db.execute(
        text(
            "INSERT INTO import_batches (id,project_id,actor_id,source,source_sha256,"
            "parser_version,status,synthetic,redaction_version,warnings,rejected_lines) "
            "VALUES (:id,:project,:actor,'local_json_fixture',repeat('c',64),"
            "'fixture-json/1.0','parsed',true,1,'[]','[]')"
        ),
        {"id": source, "project": other, "actor": owner},
    )
    db.execute(
        text(
            "INSERT INTO audit_logs (id,actor_id,actor_email,action,target,ip,result) "
            "VALUES (:id,:actor,'fixture@example.invalid','finding.status_changed',"
            ":target,'withheld','success')"
        ),
        {"id": audit, "actor": owner, "target": str(legacy_finding)},
    )
    db.execute(
        text(
            "INSERT INTO finding_transitions (finding_id, revision, project_id, batch_id, actor_id,"
            "audit_id,timestamp,from_status,to_status,confidence,rationale,reviewed) "
            "SELECT :finding,1,:project,:source,actor_id,id,timestamp,'open','fixed','potential',"
            "'remediation_verified',true FROM audit_logs WHERE id=:audit"
        ),
        {"finding": legacy_finding, "project": other, "source": source, "audit": audit},
    )
    db.exec_driver_sql("UPDATE findings SET status='fixed',status_revision=1")
    for sql in ("UPDATE finding_transitions SET reviewed=false", "DELETE FROM finding_transitions"):
        with pytest.raises(IntegrityError):
            db.exec_driver_sql(sql)
