"""Owner-scoped data access.

Every lookup of a private resource goes through these helpers, which always
filter by the requesting user. A resource that exists but belongs to someone
else is reported exactly like one that doesn't exist (404), so ids can't be
probed to learn about other users' data.
"""

from __future__ import annotations

import uuid
from typing import TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.errors import ResourceNotFoundError
from db.models import (
    ChatSession,
    Difficulty,
    Flashcard,
    JobStatus,
    ProcessingJob,
    Quiz,
    SavedVideo,
    StudyGuide,
    Summary,
    Transcript,
    Video,
)

T = TypeVar("T")


def _parse_id(value: str | uuid.UUID, what: str) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise ResourceNotFoundError(f"{what} not found.")


def _one(db: Session, stmt: Select, what: str):
    obj = db.scalar(stmt)
    if obj is None:
        raise ResourceNotFoundError(f"{what} not found.")
    return obj


# ---------------------------------------------------------------- single resources

def get_video(db: Session, user_id: uuid.UUID, video_id) -> Video:
    vid = _parse_id(video_id, "Video")
    return _one(db, select(Video).where(Video.id == vid, Video.user_id == user_id), "Video")


def get_transcript(db: Session, user_id: uuid.UUID, transcript_id) -> Transcript:
    tid = _parse_id(transcript_id, "Transcript")
    return _one(
        db,
        select(Transcript).join(Video).where(Transcript.id == tid, Video.user_id == user_id),
        "Transcript",
    )


def get_summary(db: Session, user_id: uuid.UUID, summary_id) -> Summary:
    sid = _parse_id(summary_id, "Summary")
    return _one(db, select(Summary).where(Summary.id == sid, Summary.user_id == user_id), "Summary")


def get_quiz(db: Session, user_id: uuid.UUID, quiz_id) -> Quiz:
    qid = _parse_id(quiz_id, "Quiz")
    return _one(db, select(Quiz).where(Quiz.id == qid, Quiz.user_id == user_id), "Quiz")


def get_flashcard(db: Session, user_id: uuid.UUID, flashcard_id) -> Flashcard:
    fid = _parse_id(flashcard_id, "Flashcard")
    return _one(db, select(Flashcard).where(Flashcard.id == fid, Flashcard.user_id == user_id), "Flashcard")


def get_chat_session(db: Session, user_id: uuid.UUID, session_id) -> ChatSession:
    sid = _parse_id(session_id, "Chat session")
    return _one(
        db, select(ChatSession).where(ChatSession.id == sid, ChatSession.user_id == user_id), "Chat session"
    )


def get_saved_video(db: Session, user_id: uuid.UUID, saved_id) -> SavedVideo:
    sid = _parse_id(saved_id, "Saved video")
    return _one(db, select(SavedVideo).where(SavedVideo.id == sid, SavedVideo.user_id == user_id), "Saved video")


def get_job(db: Session, user_id: uuid.UUID, job_id) -> ProcessingJob:
    jid = _parse_id(job_id, "Job")
    return _one(
        db, select(ProcessingJob).where(ProcessingJob.id == jid, ProcessingJob.user_id == user_id), "Job"
    )


# ---------------------------------------------------------------- stored results that match a request
# A transcript never changes, so its id and the options are a complete cache key.

def find_summary(db: Session, user_id: uuid.UUID, transcript_id: uuid.UUID, target_words: int | None) -> Summary | None:
    return db.scalar(select(Summary).where(
        Summary.user_id == user_id, Summary.transcript_id == transcript_id,
        Summary.target_words.is_(None) if target_words is None else Summary.target_words == target_words,
    ).order_by(Summary.created_at.desc()).limit(1))


def find_quiz(db: Session, user_id: uuid.UUID, transcript_id: uuid.UUID, difficulty: Difficulty) -> Quiz | None:
    """Only a quiz that can be answered; one that couldn't be read is worth creating again."""
    return db.scalar(select(Quiz).where(
        Quiz.user_id == user_id, Quiz.transcript_id == transcript_id, Quiz.difficulty == difficulty,
        Quiz.questions.any(),
    ).order_by(Quiz.created_at.desc()).limit(1))


def find_study_guide(db: Session, user_id: uuid.UUID, transcript_id: uuid.UUID) -> StudyGuide | None:
    return db.scalar(select(StudyGuide).where(
        StudyGuide.user_id == user_id, StudyGuide.transcript_id == transcript_id))


def find_translation(db: Session, user_id: uuid.UUID, youtube_video_id: str) -> Transcript | None:
    return db.scalar(select(Transcript).join(Video).where(
        Video.user_id == user_id, Video.youtube_video_id == youtube_video_id, Transcript.is_translation.is_(True),
    ).order_by(Transcript.created_at.desc()).limit(1))


# ---------------------------------------------------------------- lists

def list_owned(db: Session, model: type[T], user_id: uuid.UUID, limit: int, offset: int, order_col=None) -> tuple[list[T], int]:
    order_col = order_col if order_col is not None else model.created_at  # type: ignore[attr-defined]
    base = select(model).where(model.user_id == user_id)  # type: ignore[attr-defined]
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = db.scalars(base.order_by(order_col.desc()).limit(limit).offset(offset)).all()
    return list(items), total


def count_active_jobs(db: Session, user_id: uuid.UUID | None = None) -> int:
    stmt = select(func.count(ProcessingJob.id)).where(
        ProcessingJob.status.in_([JobStatus.queued, JobStatus.running])
    )
    if user_id is not None:
        stmt = stmt.where(ProcessingJob.user_id == user_id)
    return db.scalar(stmt) or 0


# ---------------------------------------------------------------- writes

def get_or_create_video(db: Session, user_id: uuid.UUID, youtube_video_id: str, url: str, metadata: dict | None = None) -> Video:
    """One row per (user, YouTube video). Metadata is refreshed when available."""
    metadata = metadata or {}

    def _apply(video: Video) -> Video:
        if metadata.get("title"):
            video.title = str(metadata["title"])[:500]
        if metadata.get("channel"):
            video.channel = str(metadata["channel"])[:255]
        if metadata.get("duration_seconds") is not None:
            video.duration_seconds = max(0, int(metadata["duration_seconds"]))
        return video

    stmt = select(Video).where(Video.user_id == user_id, Video.youtube_video_id == youtube_video_id)
    video = db.scalar(stmt)
    if video:
        return _apply(video)

    video = _apply(Video(user_id=user_id, youtube_video_id=youtube_video_id, url=url))
    try:
        with db.begin_nested():
            db.add(video)
    except IntegrityError:  # created concurrently by another job
        video = _apply(db.scalar(stmt))
    return video
