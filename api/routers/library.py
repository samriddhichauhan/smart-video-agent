"""The user's stored data: videos, transcripts, summaries, quizzes, attempts, saved videos.

Every handler requires authentication and loads resources only through the
owner-scoped helpers in ``api.repository``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api import repository
from api.dependencies import CurrentUser, get_ai_services, get_current_user, get_db
from api.errors import ConflictError, InvalidAttemptError
from api.schemas import (
    AttemptQuestionResult,
    ErrorResponse,
    Page,
    QuestionOut,
    QuizAttemptOut,
    QuizAttemptRequest,
    QuizAttemptResult,
    QuizOut,
    QuizSummaryOut,
    SavedVideoCreate,
    SavedVideoOut,
    SummaryOut,
    TranscriptInfo,
    TranscriptOut,
    VideoDetail,
    VideoOut,
)
from api.services import AIServices
from core.logging_config import get_logger
from db.models import Quiz, QuizAttempt, SavedVideo, Summary, Video

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1", tags=["library"])

_R = {401: {"model": ErrorResponse, "description": "Not authenticated"},
      404: {"model": ErrorResponse, "description": "Not found (or not yours)"}}

Limit = Query(20, ge=1, le=100)
Offset = Query(0, ge=0)


# ---------------------------------------------------------------- videos

@router.get("/library/videos", response_model=Page[VideoOut], responses=_R, summary="List your videos")
def list_videos(limit: int = Limit, offset: int = Offset,
                current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    items, total = repository.list_owned(db, Video, current.id, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/library/videos/{video_id}", response_model=VideoDetail, responses=_R, summary="Get a video and its transcripts")
def get_video(video_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return repository.get_video(db, current.id, video_id)


@router.delete("/library/videos/{video_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_R,
               summary="Delete a video with its transcripts, summaries, quizzes and chats")
def delete_video(video_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db),
                 services: AIServices = Depends(get_ai_services)):
    video = repository.get_video(db, current.id, video_id)
    db.delete(video)
    db.commit()
    try:
        services.video_chat.index.delete_video(current.id, video.id)
    except Exception:
        # Already unreachable: chat checks the video in the database first.
        logger.exception("Could not remove search data of deleted video %s", video.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- transcripts

@router.get("/library/videos/{video_id}/transcripts", response_model=list[TranscriptInfo], responses=_R,
            summary="List a video's transcripts")
def list_transcripts(video_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return repository.get_video(db, current.id, video_id).transcripts


@router.get("/library/transcripts/{transcript_id}", response_model=TranscriptOut, responses=_R,
            summary="Get a transcript with timestamped segments")
def get_transcript(transcript_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return repository.get_transcript(db, current.id, transcript_id)


# ---------------------------------------------------------------- summaries

@router.get("/library/summaries", response_model=Page[SummaryOut], responses=_R, summary="List your summaries")
def list_summaries(limit: int = Limit, offset: int = Offset,
                   current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    items, total = repository.list_owned(db, Summary, current.id, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/library/summaries/{summary_id}", response_model=SummaryOut, responses=_R, summary="Get a summary")
def get_summary(summary_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return repository.get_summary(db, current.id, summary_id)


# ---------------------------------------------------------------- quizzes & attempts

@router.get("/library/quizzes", response_model=Page[QuizSummaryOut], responses=_R, summary="List your quizzes")
def list_quizzes(limit: int = Limit, offset: int = Offset,
                 current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    items, total = repository.list_owned(db, Quiz, current.id, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/library/quizzes/{quiz_id}", response_model=QuizOut, responses=_R,
            summary="Get a quiz (answers hidden)")
def get_quiz(quiz_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = repository.get_quiz(db, current.id, quiz_id)
    return QuizOut(
        id=quiz.id, video_id=quiz.video_id, transcript_id=quiz.transcript_id, title=quiz.title,
        difficulty=quiz.difficulty, model_name=quiz.model_name, created_at=quiz.created_at, raw_text=quiz.raw_text,
        questions=[QuestionOut.model_validate(q) for q in quiz.questions],
    )


@router.post("/library/quizzes/{quiz_id}/attempts", response_model=QuizAttemptResult,
             status_code=status.HTTP_201_CREATED,
             responses={**_R, 422: {"model": ErrorResponse, "description": "Wrong number of answers or invalid option"}},
             summary="Submit answers and get your score")
def submit_attempt(quiz_id: str, body: QuizAttemptRequest,
                   current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = repository.get_quiz(db, current.id, quiz_id)
    questions = quiz.questions
    if not questions:
        raise ConflictError("This quiz has no structured questions to answer.")
    if len(body.answers) != len(questions):
        raise InvalidAttemptError(f"Expected {len(questions)} answers, got {len(body.answers)}.")

    results = []
    for q, chosen in zip(questions, body.answers):
        if chosen is not None and not 0 <= chosen < len(q.options):
            raise InvalidAttemptError(f"Answer for question {q.position + 1} must be between 0 and {len(q.options) - 1}.")
        results.append(AttemptQuestionResult(
            question_id=q.id, chosen_option=chosen, correct_option=q.correct_option,
            is_correct=chosen == q.correct_option, explanation=q.explanation,
        ))

    attempt = QuizAttempt(quiz_id=quiz.id, user_id=current.id, answers=list(body.answers),
                          score=sum(r.is_correct for r in results), total=len(results))
    db.add(attempt)
    db.commit()
    return QuizAttemptResult(**QuizAttemptOut.model_validate(attempt).model_dump(), results=results)


@router.get("/library/quizzes/{quiz_id}/attempts", response_model=list[QuizAttemptOut], responses=_R,
            summary="Your attempts at a quiz")
def list_attempts(quiz_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = repository.get_quiz(db, current.id, quiz_id)
    return db.scalars(
        select(QuizAttempt)
        .where(QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == current.id)
        .order_by(QuizAttempt.created_at.desc())
    ).all()


# ---------------------------------------------------------------- saved videos

@router.get("/library/saved-videos", response_model=Page[SavedVideoOut], responses=_R, summary="Your saved videos")
def list_saved(limit: int = Limit, offset: int = Offset,
               current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    items, total = repository.list_owned(db, SavedVideo, current.id, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/library/saved-videos", response_model=SavedVideoOut, status_code=status.HTTP_201_CREATED,
             responses={**_R, 409: {"model": ErrorResponse, "description": "Already saved"}},
             summary="Save one of your videos")
def save_video(body: SavedVideoCreate, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    video = repository.get_video(db, current.id, body.video_id)  # 404 if not yours
    saved = SavedVideo(user_id=current.id, video_id=video.id, note=body.note)
    db.add(saved)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("This video is already saved.")
    db.refresh(saved)
    return saved


@router.delete("/library/saved-videos/{saved_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_R,
               summary="Remove a saved video")
def unsave_video(saved_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(repository.get_saved_video(db, current.id, saved_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
