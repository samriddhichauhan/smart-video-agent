"""Liveness and readiness probes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from api import __version__
from api.dependencies import get_ai_services, get_job_manager
from api.jobs import JobManager
from api.schemas import HealthResponse, ReadinessResponse
from api.services import AIServices
from db.session import ping

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
def health() -> HealthResponse:
    """Returns 200 while the process is up. Does not check dependencies."""
    return HealthResponse(version=__version__)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse, "description": "A required dependency is unavailable"}},
    summary="Readiness probe",
)
def ready(
    request: Request,
    response: Response,
    services: AIServices = Depends(get_ai_services),
    manager: JobManager = Depends(get_job_manager),
) -> ReadinessResponse:
    """200 when the database is reachable and FFmpeg + the Mistral API key are configured, otherwise 503."""
    checks = {"database": ping(request.app.state.engine), **services.readiness_checks()}
    is_ready = all(checks.values())
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        checks=checks,
        jobs=manager.stats() if checks["database"] else {},
    )
