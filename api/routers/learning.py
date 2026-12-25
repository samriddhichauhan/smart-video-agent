"""Study guides, flashcard revision, progress and exports.

Creating a study guide is a background job: see ``POST /study-guides`` in ``jobs``.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api import repository
from api.dependencies import CurrentUser, get_current_user, get_db
from api.errors import ConflictError, ResourceNotFoundError
from api.progress import build_progress
from api.schemas import ErrorResponse, FlashcardOut, FlashcardReviewRequest, ProgressOut, StudyGuideOut
from api.study_pack import build_blocks
from core.exporter import render
from core.revision import RATINGS, schedule
from db.base import utcnow
from db.models import Flashcard, FlashcardReview, Quiz, StudyGuide, Summary

router = APIRouter(prefix="/api/v1/library", tags=["learning"])

_R = {401: {"model": ErrorResponse, "description": "Not authenticated"},
      404: {"model": ErrorResponse, "description": "Not found (or not yours)"}}


def _card_out(card: Flashcard, now: datetime) -> FlashcardOut:
    waits = {r: schedule(card.box, card.due_at, r, now)[1] - now for r in RATINGS}
    return FlashcardOut(
        id=card.id, position=card.position, front=card.front, back=card.back, box=card.box,
        review_count=card.review_count, due_at=card.due_at, last_reviewed_at=card.last_reviewed_at,
        due=card.due_at <= now, next_minutes={r: max(0, round(wait.total_seconds() / 60)) for r, wait in waits.items()},
    )


@router.get("/videos/{video_id}/study-guides", response_model=list[StudyGuideOut], responses=_R,
            summary="A video's study guides with their flashcards, newest first (one per transcript)")
def list_study_guides(video_id: str, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    video = repository.get_video(db, current.id, video_id)
    guides = db.scalars(select(StudyGuide).where(StudyGuide.video_id == video.id, StudyGuide.user_id == current.id)
                        .order_by(StudyGuide.created_at.desc())).all()
    now = utcnow()
    return [StudyGuideOut(
        id=g.id, video_id=g.video_id, transcript_id=g.transcript_id, chapters=g.chapters, takeaways=g.takeaways,
        notes=g.notes, definitions=g.definitions, formulas=g.formulas, model_name=g.model_name,
        created_at=g.created_at, flashcards=[_card_out(c, now) for c in g.flashcards],
    ) for g in guides]


@router.post("/flashcards/{flashcard_id}/reviews", response_model=FlashcardOut, status_code=status.HTTP_201_CREATED,
             responses=_R, summary="Record how well you knew a flashcard and schedule its return")
def review_flashcard(flashcard_id: str, body: FlashcardReviewRequest,
                     current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    card = repository.get_flashcard(db, current.id, flashcard_id)
    now = utcnow()
    card.box, card.due_at = schedule(card.box, card.due_at, body.rating, now)
    card.review_count += 1
    card.last_reviewed_at = now
    db.add(FlashcardReview(user_id=current.id, flashcard_id=card.id, rating=body.rating, created_at=now))
    db.commit()
    return _card_out(card, now)


@router.get("/progress", response_model=ProgressOut, responses={401: _R[401]}, summary="Your learning progress")
def get_progress(
    utc_offset_minutes: int = Query(0, ge=-840, le=840, description="Your time zone, e.g. 330 for India"),
    current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db),
):
    return build_progress(db, current.id, utcnow(), utc_offset_minutes)


# ---------------------------------------------------------------- export

_MEDIA = {"pdf": "application/pdf",
          "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def _newest(items: list, transcript_id: uuid.UUID | None):
    """The newest item, preferring ones made from this transcript."""
    ordered = sorted(items, key=lambda x: x.created_at, reverse=True)
    return next((x for x in ordered if x.transcript_id == transcript_id), ordered[0] if ordered else None)


@router.get(
    "/videos/{video_id}/export", response_class=Response,
    responses={**_R, 200: {"content": {m: {} for m in _MEDIA.values()}, "description": "The file"},
               409: {"model": ErrorResponse, "description": "Nothing to export yet"},
               422: {"model": ErrorResponse, "description": "Unknown format, or a language PDF can't show"}},
    summary="Download a study pack as PDF or Word",
    description="Summary, study guide, flashcards and quiz with answers. Leave out the ids to use the newest of each.",
)
def export_study_pack(
    video_id: str,
    format: Literal["pdf", "docx"] = Query(...),
    transcript_id: uuid.UUID | None = None,
    summary_id: uuid.UUID | None = None,
    quiz_id: uuid.UUID | None = None,
    current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db),
):
    video = repository.get_video(db, current.id, video_id)

    def chosen(getter, item_id, model, what: str):
        if item_id is None:
            return _newest(list(db.scalars(select(model).where(
                model.video_id == video.id, model.user_id == current.id))), transcript_id)
        item = getter(db, current.id, item_id)
        if item.video_id != video.id:
            raise ResourceNotFoundError(f"{what} not found.")
        return item

    if transcript_id and repository.get_transcript(db, current.id, transcript_id).video_id != video.id:
        raise ResourceNotFoundError("Transcript not found.")
    summary = chosen(repository.get_summary, summary_id, Summary, "Summary")
    quiz = chosen(repository.get_quiz, quiz_id, Quiz, "Quiz")
    guides = list(db.scalars(select(StudyGuide).where(
        StudyGuide.video_id == video.id, StudyGuide.user_id == current.id)))
    guide = _newest(guides, transcript_id)
    if not (summary or guide or (quiz and quiz.questions)):
        raise ConflictError("There’s nothing to export yet. Create a summary, study notes or a quiz first.")

    title = video.title or "Untitled video"
    content = render(format, title, build_blocks(video, summary, guide, quiz))
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", title).strip(" .")[:80] or "video"
    return Response(content, media_type=_MEDIA[format], headers={
        "Content-Disposition": f"attachment; filename=\"study-pack.{format}\"; filename*=UTF-8''{quote(name)}.{format}",
    })
