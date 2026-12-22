"""Pydantic request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from api.jobs import Job, JobStatus, JobType
from core.exceptions import InvalidURLError
from utils.validators import normalize_youtube_url

EXAMPLE_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


# ---------- requests ----------

class YouTubeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., max_length=2048, examples=[EXAMPLE_URL], description="YouTube video URL")

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        # Convert InvalidURLError into a pydantic validation error (HTTP 422).
        try:
            return normalize_youtube_url(value)
        except InvalidURLError as exc:
            raise ValueError(exc.user_message) from exc


class TranscriptionRequest(YouTubeRequest):
    """Transcribe a video in its original language."""


class TranslationRequest(YouTubeRequest):
    """Translate a video's speech (e.g. Hindi) to English text."""


class VideoSubmission(YouTubeRequest):
    """Full pipeline: transcript, plus an optional summary and quiz."""

    translate: bool = Field(False, description="Translate speech to English instead of transcribing")
    summarize: bool = Field(True, description="Generate an AI summary after transcription")
    quiz: bool = Field(False, description="Generate a multiple-choice quiz after transcription")


class TextTaskRequest(BaseModel):
    """Input for summary/quiz: give either raw text or a finished job's id."""

    model_config = ConfigDict(extra="forbid")

    transcript: str | None = Field(None, description="Transcript text to process")
    source_job_id: str | None = Field(
        None, description="Id of a succeeded job whose transcript should be used"
    )

    @model_validator(mode="after")
    def _exactly_one(self) -> "TextTaskRequest":
        if bool(self.transcript and self.transcript.strip()) == bool(self.source_job_id):
            raise ValueError("Provide exactly one of 'transcript' or 'source_job_id'.")
        return self


# ---------- responses ----------

class ErrorDetail(BaseModel):
    field: str
    message: str


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    error: ErrorInfo


class JobAccepted(BaseModel):
    job_id: str
    type: JobType
    status: JobStatus
    status_url: str
    result_url: str


class JobStatusResponse(BaseModel):
    job_id: str
    type: JobType
    status: JobStatus
    stage: str
    input: dict[str, Any]
    error: ErrorInfo | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    available_results: list[str] = Field(default_factory=list)

    @classmethod
    def from_job(cls, job: Job) -> "JobStatusResponse":
        return cls(
            job_id=job.id,
            type=job.type,
            status=job.status,
            stage=job.stage,
            input=job.input,
            error=ErrorInfo(**job.error) if job.error else None,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            available_results=sorted(k for k, v in job.result.items() if v is not None),
        )


class JobResultData(BaseModel):
    transcript: str | None = None
    word_count: int | None = None
    summary: str | None = None
    quiz: str | None = None


class JobResultResponse(BaseModel):
    job_id: str
    type: JobType
    status: JobStatus
    result: JobResultData


class JobListResponse(BaseModel):
    jobs: list[JobStatusResponse]


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str


class ReadinessResponse(BaseModel):
    status: str
    checks: dict[str, bool]
    jobs: dict[str, int]
