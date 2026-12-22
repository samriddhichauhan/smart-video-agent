"""FastAPI dependency providers.

Tests override these with ``app.dependency_overrides`` to inject fakes.
"""

from __future__ import annotations

from fastapi import Request

from api.jobs import JobManager
from api.services import AIServices
from core.config import Settings, get_settings


def get_app_settings() -> Settings:
    return get_settings()


def get_ai_services(request: Request) -> AIServices:
    return request.app.state.ai_services


def get_job_manager(request: Request) -> JobManager:
    return request.app.state.job_manager
