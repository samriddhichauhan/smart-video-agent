"""Pydantic request and response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from core.exceptions import InvalidURLError
from db.models import ChatRole, JobStatus, JobType, ProcessingJob
from utils.validators import normalize_youtube_url

EXAMPLE_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

PASSWORD_MIN, PASSWORD_MAX = 10, 128


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# ================================================================ errors

class ErrorDetail(BaseModel):
    field: str
    message: str


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    error: ErrorInfo


# ================================================================ auth

class RegisterRequest(StrictModel):
    email: EmailStr
    password: str = Field(..., min_length=PASSWORD_MIN, max_length=PASSWORD_MAX,
                          examples=["correct-horse-42"])
    display_name: str | None = Field(None, max_length=100)

    @field_validator("password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
            raise ValueError("Password must contain at least one letter and one digit.")
        if len(set(value)) < 4:
            raise ValueError("Password is too repetitive.")
        return value


class LoginRequest(StrictModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=PASSWORD_MAX)


class RefreshRequest(StrictModel):
    refresh_token: str = Field(..., min_length=20, max_length=200)


class LogoutRequest(StrictModel):
    refresh_token: str | None = Field(None, min_length=20, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Access token lifetime in seconds")
    refresh_expires_at: datetime


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    display_name: str | None
    created_at: datetime


# ================================================================ processing requests

class YouTubeRequest(StrictModel):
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


class TextTaskRequest(StrictModel):
    """Input for summary/quiz: exactly one of raw text, a transcript id, or a finished job's id."""

    transcript: str | None = Field(None, description="Transcript text to process")
    transcript_id: uuid.UUID | None = Field(None, description="Id of one of your stored transcripts")
    source_job_id: uuid.UUID | None = Field(None, description="Id of one of your jobs that produced a transcript")

    @model_validator(mode="after")
    def _exactly_one(self) -> "TextTaskRequest":
        given = [bool(self.transcript), self.transcript_id is not None, self.source_job_id is not None]
        if sum(given) != 1:
            raise ValueError("Provide exactly one of 'transcript', 'transcript_id' or 'source_job_id'.")
        return self


# ================================================================ jobs

class JobAccepted(BaseModel):
    job_id: uuid.UUID
    type: JobType
    status: JobStatus
    status_url: str
    result_url: str


class JobStatusResponse(BaseModel):
    job_id: uuid.UUID
    type: JobType
    status: JobStatus
    stage: str
    input: dict[str, Any]
    error: ErrorInfo | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    video_id: uuid.UUID | None = None
    transcript_id: uuid.UUID | None = None
    summary_id: uuid.UUID | None = None
    quiz_id: uuid.UUID | None = None

    @classmethod
    def from_job(cls, job: ProcessingJob) -> "JobStatusResponse":
        return cls(
            job_id=job.id,
            type=job.type,
            status=job.status,
            stage=job.stage,
            input=job.input or {},
            error=ErrorInfo(code=job.error_code, message=job.error_message or "") if job.error_code else None,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            video_id=job.video_id,
            transcript_id=job.transcript_id,
            summary_id=job.summary_id,
            quiz_id=job.quiz_id,
        )


class JobResultData(BaseModel):
    video_id: uuid.UUID | None = None
    transcript_id: uuid.UUID | None = None
    transcript: str | None = None
    word_count: int | None = None
    summary_id: uuid.UUID | None = None
    summary: str | None = None
    quiz_id: uuid.UUID | None = None
    quiz: str | None = None


class JobResultResponse(BaseModel):
    job_id: uuid.UUID
    type: JobType
    status: JobStatus
    result: JobResultData


# ================================================================ library

class VideoOut(ORMModel):
    id: uuid.UUID
    youtube_video_id: str
    url: str
    title: str | None
    channel: str | None
    duration_seconds: int | None
    created_at: datetime


class TranscriptInfo(ORMModel):
    id: uuid.UUID
    video_id: uuid.UUID
    language: str | None
    is_translation: bool
    word_count: int
    model_name: str | None
    created_at: datetime


class VideoDetail(VideoOut):
    transcripts: list[TranscriptInfo]


class SegmentOut(ORMModel):
    position: int
    start_seconds: float
    end_seconds: float
    text: str


class TranscriptOut(TranscriptInfo):
    text: str
    segments: list[SegmentOut]


class SummaryOut(ORMModel):
    id: uuid.UUID
    video_id: uuid.UUID | None
    transcript_id: uuid.UUID | None
    content: str
    model_name: str | None
    created_at: datetime


class QuestionOut(ORMModel):
    id: uuid.UUID
    position: int
    prompt: str
    options: list[str]


class QuestionWithAnswer(QuestionOut):
    correct_option: int


class QuizOut(ORMModel):
    id: uuid.UUID
    video_id: uuid.UUID | None
    transcript_id: uuid.UUID | None
    title: str | None
    model_name: str | None
    created_at: datetime
    questions: list[QuestionOut] = Field(description="Correct answers are hidden until you submit an attempt")
    raw_text: str


class QuizSummaryOut(ORMModel):
    id: uuid.UUID
    video_id: uuid.UUID | None
    title: str | None
    created_at: datetime


class QuizAttemptRequest(StrictModel):
    answers: list[int | None] = Field(
        ..., max_length=100,
        description="Chosen option index (0-3) per question, in order; null to skip",
        examples=[[1, 0, None, 3]],
    )


class AttemptQuestionResult(BaseModel):
    question_id: uuid.UUID
    chosen_option: int | None
    correct_option: int
    is_correct: bool


class QuizAttemptOut(ORMModel):
    id: uuid.UUID
    quiz_id: uuid.UUID
    score: int
    total: int
    answers: list[int | None]
    created_at: datetime


class QuizAttemptResult(QuizAttemptOut):
    results: list[AttemptQuestionResult]


class SavedVideoCreate(StrictModel):
    video_id: uuid.UUID
    note: str | None = Field(None, max_length=1000)


class SavedVideoOut(ORMModel):
    id: uuid.UUID
    video_id: uuid.UUID
    note: str | None
    created_at: datetime
    video: VideoOut


# ================================================================ chat

class ChatSessionCreate(StrictModel):
    video_id: uuid.UUID
    title: str | None = Field(None, max_length=200)


class ChatSessionOut(ORMModel):
    id: uuid.UUID
    video_id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class ChatMessageCreate(StrictModel):
    content: str = Field(..., min_length=1, max_length=4000)


class ChatAsk(StrictModel):
    question: str = Field(..., min_length=1, max_length=2000)
    transcript_id: uuid.UUID | None = Field(
        None, description="One of the video's transcripts. Defaults to the newest.")


class CitationOut(BaseModel):
    n: int = Field(description="The number used in the answer text, e.g. [2]")
    start_seconds: float | None = Field(description="Where to jump to; null if the transcript has no timestamps")
    quote: str


class ChatMessageOut(ORMModel):
    id: uuid.UUID
    role: ChatRole
    content: str
    citations: list[CitationOut] | None = None
    grounding: Literal["grounded", "unverified", "not_found"] | None = Field(
        None, description="Answers only: whether the text matched the transcript, or no answer was found")
    created_at: datetime


# ================================================================ health

class HealthResponse(BaseModel):
    status: str = "ok"
    version: str


class ReadinessResponse(BaseModel):
    status: str
    checks: dict[str, bool]
    jobs: dict[str, int]
