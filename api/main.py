"""FastAPI application factory.

Run with:  uvicorn api.main:app --reload
Docs at:   http://127.0.0.1:8000/docs  (Swagger UI)  and  /redoc

The database schema is managed by Alembic (``alembic upgrade head``); the app
never creates tables itself.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from api import __version__
from api.errors import register_exception_handlers
from api.jobs import JobManager
from api.routers import auth, chat, health, jobs, learning, library
from api.security import get_jwt_secret
from api.services import AIServices, DefaultAIServices
from core.config import get_settings
from core.logging_config import get_logger, setup_logging
from db.session import build_engine, build_session_factory

logger = get_logger(__name__)

DESCRIPTION = """
Turn YouTube videos into transcripts, English translations, AI summaries,
study notes, flashcards and quizzes.

**Authentication:** register, then log in at `/api/v1/auth/login` and send the
access token as `Authorization: Bearer <token>` (use the **Authorize** button).
Every resource is private to the user who created it.

**Processing:** every processing endpoint returns `202 Accepted` with a `job_id`.
Poll `GET /api/v1/jobs/{job_id}` until `status` is `succeeded` or `failed`,
then fetch `GET /api/v1/jobs/{job_id}/result`. Results are also stored in your library.
"""


def create_app(
    ai_services: AIServices | None = None,
    job_manager: JobManager | None = None,
    engine: Engine | None = None,
) -> FastAPI:
    """Build the app. Tests pass fake services, a test engine and/or a job manager."""
    setup_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = get_settings()
        get_jwt_secret(settings)  # fail fast if the secret is missing/weak in production
        app.state.engine = engine or build_engine(settings.require_database_url())
        app.state.session_factory = build_session_factory(app.state.engine)
        app.state.ai_services = ai_services or DefaultAIServices()
        app.state.job_manager = job_manager or JobManager.from_settings(settings, app.state.session_factory)
        try:
            app.state.job_manager.recover_interrupted()
        except Exception:
            logger.exception("Could not check for interrupted jobs (is the database migrated?)")
        logger.info("API started (version %s)", __version__)
        yield
        app.state.job_manager.shutdown()
        if engine is None:
            app.state.engine.dispose()
        logger.info("API stopped")

    app = FastAPI(
        title="AI Video Assistant API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    register_exception_handlers(app)
    for module in (health, auth, jobs, library, learning, chat):
        app.include_router(module.router)
    return app


app = create_app()
