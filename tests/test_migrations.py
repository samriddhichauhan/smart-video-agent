"""Alembic migrations: apply cleanly, match the models exactly, and roll back.

Runs on SQLite always. Set TEST_DATABASE_URL to an empty PostgreSQL database
to run the same checks against PostgreSQL.
"""

import os

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from db import models  # noqa: F401
from db.base import Base
from db.session import build_engine

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _urls(tmp_path):
    urls = [f"sqlite:///{tmp_path / 'migrate.db'}"]
    if os.getenv("TEST_DATABASE_URL"):
        urls.append(os.environ["TEST_DATABASE_URL"])
    return urls


def _config(url):
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture(params=["sqlite", "postgresql"])
def db_url(request, tmp_path):
    if request.param == "sqlite":
        return f"sqlite:///{tmp_path / 'migrate.db'}"
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    return url


def test_upgrade_creates_all_tables_and_matches_models(db_url):
    cfg = _config(db_url)
    command.upgrade(cfg, "head")
    engine = build_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert tables == set(Base.metadata.tables)
        with engine.connect() as conn:
            ctx = MigrationContext.configure(conn, opts={"compare_type": True})
            diff = compare_metadata(ctx, Base.metadata)
        assert diff == [], f"Models and migrations differ - create a new migration:\n{diff}"
    finally:
        command.downgrade(cfg, "base")
        engine.dispose()


def test_downgrade_removes_everything(db_url):
    cfg = _config(db_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    engine = build_engine(db_url)
    try:
        assert set(inspect(engine).get_table_names()) - {"alembic_version"} == set()
    finally:
        engine.dispose()


def test_expected_indexes_exist(db_url):
    cfg = _config(db_url)
    command.upgrade(cfg, "head")
    engine = build_engine(db_url)
    try:
        insp = inspect(engine)
        def names(table):
            idx = {i["name"] for i in insp.get_indexes(table)}
            uq = {u["name"] for u in insp.get_unique_constraints(table)}
            return idx | uq
        assert "uq_users_email" in names("users")
        assert "uq_refresh_tokens_token_hash" in names("refresh_tokens")
        assert "uq_videos_user_id_youtube_video_id" in names("videos")
        assert "ix_processing_jobs_user_id_created_at" in names("processing_jobs")
        assert "uq_transcript_segments_transcript_id_position" in names("transcript_segments")
        assert "uq_saved_videos_user_id_video_id" in names("saved_videos")
        assert "ix_chat_messages_session_id_created_at" in names("chat_messages")
    finally:
        command.downgrade(cfg, "base")
        engine.dispose()


def test_learning_migration_keeps_existing_data_and_checks(db_url):
    """0003 rebuilds processing_jobs on SQLite: rows, links and CHECK constraints must survive."""
    import sqlalchemy as sa
    cfg = _config(db_url)
    command.upgrade(cfg, "0002")
    engine = build_engine(db_url)
    ids = {n: f"{i:032x}" for i, n in enumerate(("user", "video", "summary", "job"), start=1)}
    now = "2026-12-24 10:00:00+00:00"

    def add_job(conn, job_id, kind, status="succeeded"):
        conn.execute(sa.text(
            "INSERT INTO processing_jobs (id, user_id, type, status, stage, input, summary_id, created_at) "
            "VALUES (:id, :user, :kind, :status, 'x', '{}', :summary, :now)"),
            {**ids, "id": job_id, "kind": kind, "status": status, "now": now})

    try:
        with engine.begin() as conn:
            conn.execute(sa.text("INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) "
                                 "VALUES (:user, 'a@b.c', 'x', true, :now, :now)"), {**ids, "now": now})
            conn.execute(sa.text("INSERT INTO summaries (id, user_id, content, created_at) "
                                 "VALUES (:summary, :user, 'kept', :now)"), {**ids, "now": now})
            add_job(conn, ids["job"], "summary")
        command.upgrade(cfg, "head")
        with engine.begin() as conn:
            assert conn.execute(sa.text("SELECT content, target_words FROM summaries")).all() == [("kept", None)]
            linked = conn.execute(sa.text("SELECT summary_id FROM processing_jobs")).scalar_one()
            assert str(linked).replace("-", "") == ids["summary"]
            add_job(conn, f"{10:032x}", "study_guide")
        for kind, status in (("nonsense", "queued"), ("summary", "nonsense")):
            with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
                add_job(conn, f"{11:032x}", kind, status)
        command.downgrade(cfg, "0002")
        with engine.begin() as conn:
            assert conn.execute(sa.text("SELECT type, stage FROM processing_jobs")).all() == [("summary", "x")]
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
            add_job(conn, f"{12:032x}", "study_guide")
    finally:
        command.downgrade(cfg, "base")
        engine.dispose()
