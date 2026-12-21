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

HEAD = "b7d2e91a4c83"
PREVIOUS = "93e710b912f0"
LEGACY = "ea990decab85"
CLEANUP = "scan_cleanup_tasks"


def test_revision_chain() -> None:
    scripts = ScriptDirectory.from_config(Config("alembic.ini"))
    assert Path(scripts.dir).resolve() == Path("migrations").resolve()
    assert scripts.get_heads() == [HEAD]
    assert [rev.revision for rev in scripts.walk_revisions()] == [
        HEAD,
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
    command.upgrade(cfg, "head")
    verify_head(db)
    assert snapshot(db) == previous

    if db.exec_driver_sql("SELECT current_schema()").scalar_one() == "b2_rollback":
        # Only the cleanup revision is reversible here, and only while its table is empty.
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
