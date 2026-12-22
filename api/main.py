"""FastAPI application factory.

Run with:  uvicorn api.main:app --reload
Docs at:   http://127.0.0.1:8000/docs  (Swagger UI)  and  /redoc
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from api import __version__
from api.errors import register_exception_handlers
from api.jobs import JobManager
from api.routers import health, jobs
from api.services import AIServices, DefaultAIServices
from core.config import get_settings
from core.logging_config import get_logger, setup_logging

logger = get_logger(__name__)

DESCRIPTION = """
Turn YouTube videos into transcripts, English translations, AI summaries and quizzes.

**How it works:** every processing endpoint returns `202 Accepted` with a `job_id`.
Poll `GET /api/v1/jobs/{job_id}` until `status` is `succeeded` or `failed`,
then fetch `GET /api/v1/jobs/{job_id}/result`.
"""


def create_app(
    ai_services: AIServices | None = None,
    job_manager: JobManager | None = None,
) -> FastAPI:
    """Build the app. Tests pass fake services and a custom job manager."""
    setup_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.ai_services = ai_services or DefaultAIServices()
        app.state.job_manager = job_manager or JobManager.from_settings(get_settings())
        logger.info("API started (version %s)", __version__)
        yield
        app.state.job_manager.shutdown()
        logger.info("API stopped")

    app = FastAPI(
        title="AI Video Assistant API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(jobs.router)
    return app


app = create_app()
