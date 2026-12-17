"""A stranger's first run is `alembic upgrade head` on an empty database. It must work, and match the models."""
import psycopg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.config import ROOT, settings
from app.db.migration_filter import include_object
from app.db.models import Base
from tests.conftest import ADMIN_URL

NAME = "agents_migrations_test"


@pytest.fixture
def fresh_db(monkeypatch):
    with psycopg.connect(ADMIN_URL, autocommit=True) as c:
        c.execute(f"drop database if exists {NAME} with (force)")
        c.execute(f"create database {NAME}")
    url = settings.database_url.rsplit("/", 1)[0] + f"/{NAME}"
    monkeypatch.setattr(settings, "database_url", url)       # migrations/env.py reads it
    yield url
    with psycopg.connect(ADMIN_URL, autocommit=True) as c:
        c.execute(f"drop database if exists {NAME} with (force)")


def alembic_config() -> Config:
    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    return cfg


def test_upgrade_head_works_on_an_empty_database_and_matches_the_models(fresh_db):
    command.upgrade(alembic_config(), "head")
    eng = create_engine(fresh_db)
    try:
        assert {"runs", "events", "documents", "chunks", "alembic_version"} <= set(inspect(eng).get_table_names())
        assert "tokens_used" in {c["name"] for c in inspect(eng).get_columns("runs")}
        with eng.connect() as conn:
            ctx = MigrationContext.configure(conn, opts={"include_object": include_object, "compare_type": True})
            assert compare_metadata(ctx, Base.metadata) == []        # migrations and models agree
    finally:
        eng.dispose()


def test_a_database_that_also_has_langgraph_tables_is_not_reported_as_drifting(fresh_db):
    command.upgrade(alembic_config(), "head")
    eng = create_engine(fresh_db)
    try:
        with eng.begin() as conn:
            conn.exec_driver_sql("create table checkpoints (thread_id text primary key)")      # what the checkpointer creates at runtime
            conn.exec_driver_sql("create table checkpoint_migrations (v integer primary key)")
        with eng.connect() as conn:
            ctx = MigrationContext.configure(conn, opts={"include_object": include_object})
            assert compare_metadata(ctx, Base.metadata) == []
    finally:
        eng.dispose()


def test_a_model_change_without_a_migration_is_detected(fresh_db):
    command.upgrade(alembic_config(), "head")
    eng = create_engine(fresh_db)
    try:
        with eng.begin() as conn:
            conn.exec_driver_sql("alter table runs drop column tokens_used")      # simulate a model that has a column the migrations lack
        with eng.connect() as conn:
            ctx = MigrationContext.configure(conn, opts={"include_object": include_object})
            diff = compare_metadata(ctx, Base.metadata)
        assert any(d[0] == "add_column" and d[3].name == "tokens_used" for d in diff)
    finally:
        eng.dispose()


def test_downgrade_then_upgrade_round_trips(fresh_db):
    cfg = alembic_config()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
