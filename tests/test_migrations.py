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
