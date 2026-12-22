"""Processing endpoints. Handlers authenticate, validate input and enqueue
background jobs; they never download, transcribe or call the LLM themselves."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from api import repository, workflows
from api.dependencies import (
    CurrentUser,
    get_ai_services,
    get_app_settings,
    get_current_user,
    get_db,
    get_job_manager,
)
from api.errors import JobFailedError, JobNotReadyError
from api.jobs import JobManager
from api.schemas import (
    ErrorResponse,
    JobAccepted,
    JobResultData,
    JobResultResponse,
    JobStatusResponse,
    Page,
    TextTaskRequest,
    TranscriptionRequest,
    TranslationRequest,
    VideoSubmission,
)
from api.services import AIServices
from core.config import Settings
from core.exceptions import ProcessingLimitError
from db.models import JobStatus, JobType, ProcessingJob
from utils.validators import extract_video_id

router = APIRouter(prefix="/api/v1", tags=["processing"])

_AUTH = {401: {"model": ErrorResponse, "description": "Not authenticated"}}
_ERRORS = {
    **_AUTH,
    413: {"model": ErrorResponse, "description": "Input exceeds a processing limit"},
    422: {"model": ErrorResponse, "description": "Invalid input"},
    429: {"model": ErrorResponse, "description": "Too many jobs in progress"},
}
_NOT_FOUND = {404: {"model": ErrorResponse, "description": "Not found (or not yours)"}}


def _accepted(job: ProcessingJob, response: Response) -> JobAccepted:
    status_url = f"/api/v1/jobs/{job.id}"
    response.headers["Location"] = status_url
    return JobAccepted(job_id=job.id, type=job.type, status=job.status,
                       status_url=status_url, result_url=f"{status_url}/result")


def _resolve_text(body: TextTaskRequest, db: Session, current: CurrentUser, settings: Settings) -> tuple[str, dict, dict]:
    """Return (text, job input record, links) — every referenced resource must belong to the caller."""
    links: dict = {}
    if body.source_job_id:
        source = repository.get_job(db, current.id, body.source_job_id)
        if source.transcript_id is None:
            raise JobNotReadyError(f"Job '{source.id}' has no transcript yet (status: {source.status.value}).")
        transcript = repository.get_transcript(db, current.id, source.transcript_id)
        job_input = {"source_job_id": str(source.id)}
    elif body.transcript_id:
        transcript = repository.get_transcript(db, current.id, body.transcript_id)
        job_input = {"transcript_id": str(transcript.id)}
    else:
        transcript = None
        job_input = {}

    if transcript is not None:
        text = transcript.text
        links = {"video_id": transcript.video_id, "transcript_id": transcript.id}
    else:
        text = body.transcript or ""

    limit = settings.max_llm_input_chars
    if len(text) > limit:
        raise ProcessingLimitError(f"Transcript is {len(text):,} characters; the limit is {limit:,}.")
    job_input["transcript_chars"] = len(text)
    return text, job_input, links


def _submit_media(manager, services, current, job_type: JobType, url: str, translate: bool, **extra):
    youtube_id = extract_video_id(url)
    if job_type == JobType.video:
        work = workflows.video_pipeline_work(services, url, youtube_id, translate, extra["summarize"], extra["quiz"])
    else:
        work = workflows.transcription_work(services, url, youtube_id, translate)
    return manager.submit(
        current.id, job_type, work, pool="media",
        job_input={"url": url, "video_id": youtube_id, "translate": translate, **extra},
    )


@router.post("/videos", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED, responses=_ERRORS,
             summary="Submit a video for full processing",
             description="Transcribes (or translates) a YouTube video, then optionally summarizes it and "
                         "generates a quiz. Returns immediately with a job id; poll the status URL.")
def submit_video(
    body: VideoSubmission, response: Response,
    current: CurrentUser = Depends(get_current_user),
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
) -> JobAccepted:
    job = _submit_media(manager, services, current, JobType.video, body.url, body.translate,
                        summarize=body.summarize, quiz=body.quiz)
    return _accepted(job, response)


@router.post("/transcriptions", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED,
             responses=_ERRORS, summary="Transcribe a video")
def create_transcription(
    body: TranscriptionRequest, response: Response,
    current: CurrentUser = Depends(get_current_user),
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
) -> JobAccepted:
    return _accepted(_submit_media(manager, services, current, JobType.transcription, body.url, False), response)


@router.post("/translations", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED,
             responses=_ERRORS, summary="Translate a video's speech to English")
def create_translation(
    body: TranslationRequest, response: Response,
    current: CurrentUser = Depends(get_current_user),
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
) -> JobAccepted:
    return _accepted(_submit_media(manager, services, current, JobType.translation, body.url, True), response)


_TEXT_RESPONSES = {**_ERRORS, **_NOT_FOUND,
                   409: {"model": ErrorResponse, "description": "Source job has no transcript"}}


@router.post("/summaries", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED,
             responses=_TEXT_RESPONSES, summary="Summarize a transcript")
def create_summary(
    body: TextTaskRequest, response: Response,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
    settings: Settings = Depends(get_app_settings),
) -> JobAccepted:
    text, job_input, links = _resolve_text(body, db, current, settings)
    job = manager.submit(current.id, JobType.summary, workflows.summary_work(services, text, **links),
                         pool="llm", job_input=job_input)
    return _accepted(job, response)


@router.post("/quizzes", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED,
             responses=_TEXT_RESPONSES, summary="Generate a multiple-choice quiz from a transcript")
def create_quiz(
    body: TextTaskRequest, response: Response,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    manager: JobManager = Depends(get_job_manager),
    services: AIServices = Depends(get_ai_services),
    settings: Settings = Depends(get_app_settings),
) -> JobAccepted:
    text, job_input, links = _resolve_text(body, db, current, settings)
    job = manager.submit(current.id, JobType.quiz, workflows.quiz_work(services, text, **links),
                         pool="llm", job_input=job_input)
    return _accepted(job, response)


@router.get("/jobs", response_model=Page[JobStatusResponse], responses=_AUTH, summary="List your jobs")
def list_jobs(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Page[JobStatusResponse]:
    items, total = repository.list_owned(db, ProcessingJob, current.id, limit, offset)
    return Page(items=[JobStatusResponse.from_job(j) for j in items], total=total, limit=limit, offset=offset)


@router.get("/jobs/{job_id}", response_model=JobStatusResponse, responses={**_AUTH, **_NOT_FOUND},
            summary="Get job status")
def get_job_status(job_id: str, current: CurrentUser = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> JobStatusResponse:
    return JobStatusResponse.from_job(repository.get_job(db, current.id, job_id))


@router.get("/jobs/{job_id}/result", response_model=JobResultResponse,
            responses={**_AUTH, **_NOT_FOUND, 409: {"model": ErrorResponse, "description": "Job not finished, or it failed"}},
            summary="Get job result")
def get_job_result(job_id: str, current: CurrentUser = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> JobResultResponse:
    job = repository.get_job(db, current.id, job_id)
    if job.status == JobStatus.failed:
        raise JobFailedError(f"Job failed: {job.error_message or 'unknown error'}")
    if job.status != JobStatus.succeeded:
        raise JobNotReadyError(f"Job is still {job.status.value} (stage: {job.stage}).")
    return JobResultResponse(
        job_id=job.id, type=job.type, status=job.status,
        result=JobResultData(
            video_id=job.video_id,
            transcript_id=job.transcript_id,
            transcript=job.transcript.text if job.transcript else None,
            word_count=job.transcript.word_count if job.transcript else None,
            summary_id=job.summary_id,
            summary=job.summary.content if job.summary else None,
            quiz_id=job.quiz_id,
            quiz=job.quiz.raw_text if job.quiz else None,
        ),
    )
