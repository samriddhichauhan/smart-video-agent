"""Centralized API error handling.

Every error response uses one shape:

    {"error": {"code": "invalid_url", "message": "...", "details": [...]}}
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.exporter import ExportError
from core.exceptions import (
    AudioProcessingError,
    ConfigurationError,
    InvalidURLError,
    LLMError,
    ProcessingLimitError,
    TranscriptionError,
    VideoAssistantError,
)
from core.logging_config import get_logger

logger = get_logger(__name__)


class QueueFullError(VideoAssistantError):
    """Too many jobs are queued or running."""


class JobNotFoundError(VideoAssistantError):
    """No job exists with the requested id."""


class JobNotReadyError(VideoAssistantError):
    """The job exists but has not produced the requested result."""


class JobFailedError(VideoAssistantError):
    """The job finished with an error, so it has no result."""


class AuthenticationError(VideoAssistantError):
    """Missing, invalid, expired or revoked credentials."""

    user_message = "Not authenticated."


class EmailTakenError(VideoAssistantError):
    """Registration with an email that already has an account."""


class ResourceNotFoundError(VideoAssistantError):
    """The resource doesn't exist *or belongs to another user* (never reveal which)."""


class ConflictError(VideoAssistantError):
    """The request conflicts with the current state of a resource."""


class InvalidAttemptError(VideoAssistantError):
    """A quiz attempt doesn't match the quiz's questions."""


# exception class -> (error code, HTTP status). Checked in order, first match wins.
ERROR_MAP: list[tuple[type[VideoAssistantError], str, int]] = [
    (AuthenticationError, "not_authenticated", 401),
    (EmailTakenError, "email_taken", 409),
    (ResourceNotFoundError, "not_found", 404),
    (ConflictError, "conflict", 409),
    (InvalidAttemptError, "invalid_attempt", 422),
    (InvalidURLError, "invalid_url", 422),
    (ProcessingLimitError, "processing_limit_exceeded", 413),
    (QueueFullError, "queue_full", 429),
    (JobNotFoundError, "job_not_found", 404),
    (JobNotReadyError, "job_not_ready", 409),
    (ExportError, "export_unsupported", 422),
    (JobFailedError, "job_failed", 409),
    (ConfigurationError, "service_misconfigured", 503),
    (AudioProcessingError, "audio_processing_failed", 502),
    (TranscriptionError, "transcription_failed", 500),
    (LLMError, "llm_failed", 502),
]


def describe_error(exc: VideoAssistantError) -> tuple[str, int]:
    for cls, code, status in ERROR_MAP:
        if isinstance(exc, cls):
            return code, status
    return "application_error", 500


def error_body(code: str, message: str, details: list | None = None) -> dict:
    body: dict = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return body


async def _app_error_handler(request: Request, exc: VideoAssistantError) -> JSONResponse:
    code, status = describe_error(exc)
    if status >= 500:
        logger.warning("%s %s -> %s: %s", request.method, request.url.path, code, exc.user_message)
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(error_body(code, exc.user_message), status_code=status, headers=headers)


async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = []
    for err in exc.errors():
        msg = err.get("msg", "Invalid value")
        # Pydantic prefixes errors raised in validators with "Value error, ".
        msg = msg.removeprefix("Value error, ")
        details.append({"field": ".".join(str(p) for p in err.get("loc", []) if p != "body"), "message": msg})
    message = details[0]["message"] if len(details) == 1 else "Request validation failed."
    return JSONResponse(error_body("validation_error", message, details), status_code=422)


async def _http_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return JSONResponse(error_body(code, str(exc.detail)), status_code=exc.status_code)


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    # Full traceback goes to the logs; the client gets no internal details.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(error_body("internal_error", "An unexpected error occurred."), status_code=500)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(VideoAssistantError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
