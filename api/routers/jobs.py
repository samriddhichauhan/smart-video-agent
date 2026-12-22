"""Processing endpoints. Handlers validate input and enqueue background jobs;
they never download, transcribe or call the LLM themselves."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status

from api import workflows
from api.dependencies import get_ai_services, get_app_settings, get_job_manager
from api.errors import JobFailedError, JobNotFoundError, JobNotReadyError
from api.jobs import Job, JobManager, JobStatus, JobType
from api.schemas import (
    ErrorResponse,
    JobAccepted,
    JobListResponse,
    JobResultData,
    JobResultResponse,
    JobStatusResponse,
    TextTaskRequest,
    TranscriptionRequest,
    TranslationRequest,
    VideoSubmission,
)
from api.services import AIServices
from core.config import Settings
from core.exceptions import ProcessingLimitError
from utils.validators import extract_video_id

router = APIRouter(prefix="/api/v1", tags=["processing"])

_ERRORS = {
    413: {"model": ErrorResponse, "description": "Input exceeds a processing limit"},
    422: {"model": ErrorResponse, "description": "Invalid input"},
    429: {"model": ErrorResponse, "description": "Too many jobs in progress"},
}
_NOT_FOUND = {404: {"model": ErrorResponse, "description": "Job not found"}}


def _accepted(job: Job, response: Response) -> JobAccepted:
    status_url = f"/api/v1/jobs/{job.id}"
    response.headers["Location"] = status_url
    return JobAccepted(
        job_id=job.id,
        type=job.type,
        status=job.status,
        status_url=status_url,
        result_url=f"{status_url}/result",
    )


def _get_job_or_404(manager: JobManager, job_id: str) -> Job:
    job = manager.get(job_id)
    if job is None:
        raise JobNotFoundError(f"Job '{job_id}' was not found.")
    return job


def _resolve_text(body: TextTaskRequest, manager: JobManager, settings: Settings) -> tuple[str, dict]:
    """Return the transcript to process (raw text or from an earlier job) and the job input record."""
    if body.source_job_id:
        source = _get_job_or_404(manager, body.source_job_id)
        transcript = source.result.get("transcript")
        if source.status != JobStatus.succeeded and not transcript:
            raise JobNotReadyError(f"Job '{source.id}' has no transcript yet (status: {source.status.value}).")
        if not transcript:
            raise JobNotReadyError(f"Job '{source.id}' did not produce a transcript.")
        job_input = {"source_job_id": source.id}
    else:
        transcript = body.transcript or ""
        job_input = {}

    limit = settings.max_llm_input_chars
    if len(transcript) > limit:
        raise ProcessingLimitError(
            f"Transcript is {len(transcript):,} characters; the limit is {limit:,}."
        )
    job_input["transcript_chars"] = len(transcript)
    return transcript, job_input


@router.post(
    "/videos",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_ERRORS,
    summary="Submit a video for full processing",
    description="Transcribes (or translates) a YouTube video, then optionally summarizes it and "
                "generates a quiz. Returns immediately with a job id; poll the status URL.",
)
def submit_video(
    body: VideoSubmission,
    response: Response,
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
) -> JobAccepted:
    job = manager.submit(
        JobType.video,
        workflows.video_pipeline_work(services, body.url, body.translate, body.summarize, body.quiz),
        pool="media",
        job_input={
            "url": body.url,
            "video_id": extract_video_id(body.url),
            "translate": body.translate,
            "summarize": body.summarize,
            "quiz": body.quiz,
        },
    )
    return _accepted(job, response)


@router.post(
    "/transcriptions",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_ERRORS,
    summary="Transcribe a video",
)
def create_transcription(
    body: TranscriptionRequest,
    response: Response,
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
) -> JobAccepted:
    job = manager.submit(
        JobType.transcription,
        workflows.transcription_work(services, body.url, translate=False),
        pool="media",
        job_input={"url": body.url, "video_id": extract_video_id(body.url)},
    )
    return _accepted(job, response)


@router.post(
    "/translations",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_ERRORS,
    summary="Translate a video's speech to English",
)
def create_translation(
    body: TranslationRequest,
    response: Response,
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
) -> JobAccepted:
    job = manager.submit(
        JobType.translation,
        workflows.transcription_work(services, body.url, translate=True),
        pool="media",
        job_input={"url": body.url, "video_id": extract_video_id(body.url)},
    )
    return _accepted(job, response)


@router.post(
    "/summaries",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses={**_ERRORS, **_NOT_FOUND, 409: {"model": ErrorResponse, "description": "Source job has no transcript"}},
    summary="Summarize a transcript",
)
def create_summary(
    body: TextTaskRequest,
    response: Response,
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
    settings: Settings = Depends(get_app_settings),
) -> JobAccepted:
    text, job_input = _resolve_text(body, manager, settings)
    job = manager.submit(JobType.summary, workflows.summary_work(services, text), pool="llm", job_input=job_input)
    return _accepted(job, response)


@router.post(
    "/quizzes",
    response_model=JobAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    responses={**_ERRORS, **_NOT_FOUND, 409: {"model": ErrorResponse, "description": "Source job has no transcript"}},
    summary="Generate a multiple-choice quiz from a transcript",
)
def create_quiz(
    body: TextTaskRequest,
    response: Response,
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
    settings: Settings = Depends(get_app_settings),
) -> JobAccepted:
    text, job_input = _resolve_text(body, manager, settings)
    job = manager.submit(JobType.quiz, workflows.quiz_work(services, text), pool="llm", job_input=job_input)
    return _accepted(job, response)


@router.get("/jobs", response_model=JobListResponse, summary="List recent jobs")
def list_jobs(
    limit: int = Query(20, ge=1, le=100),
    manager: JobManager = Depends(get_job_manager),
) -> JobListResponse:
    return JobListResponse(jobs=[JobStatusResponse.from_job(j) for j in manager.list(limit)])


@router.get(
    "/jobs/{job_id}",
    response_model=JobStatusResponse,
    responses=_NOT_FOUND,
    summary="Get job status",
)
def get_job_status(job_id: str, manager: JobManager = Depends(get_job_manager)) -> JobStatusResponse:
    return JobStatusResponse.from_job(_get_job_or_404(manager, job_id))


@router.get(
    "/jobs/{job_id}/result",
    response_model=JobResultResponse,
    responses={**_NOT_FOUND, 409: {"model": ErrorResponse, "description": "Job not finished, or it failed"}},
    summary="Get job result",
)
def get_job_result(job_id: str, manager: JobManager = Depends(get_job_manager)) -> JobResultResponse:
    job = _get_job_or_404(manager, job_id)
    if job.status == JobStatus.failed:
        message = job.error["message"] if job.error else "The job failed."
        raise JobFailedError(f"Job failed: {message}")
    if job.status != JobStatus.succeeded:
        raise JobNotReadyError(f"Job is still {job.status.value} (stage: {job.stage}).")
    return JobResultResponse(job_id=job.id, type=job.type, status=job.status, result=JobResultData(**job.result))
