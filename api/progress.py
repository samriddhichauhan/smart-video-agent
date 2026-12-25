"""Learning progress for one user, computed from their quiz attempts and flashcard reviews."""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from api.schemas import ActivityDay, LevelScore, ProgressOut, VideoProgress
from core.revision import MASTERED_BOX
from db.models import Difficulty, Flashcard, FlashcardReview, Quiz, QuizAttempt, StudyGuide, Video

ACTIVITY_DAYS = 14


def _streak(days: set[date], today: date) -> int:
    # Not having studied yet today doesn't break a streak.
    day = today if today in days else today - timedelta(days=1)
    streak = 0
    while day in days:
        streak += 1
        day -= timedelta(days=1)
    return streak


def _percent(scores: list[float]) -> int | None:
    return round(100 * sum(scores) / len(scores)) if scores else None


def build_progress(db: Session, user_id: uuid.UUID, now: datetime, utc_offset_minutes: int = 0) -> ProgressOut:
    """``utc_offset_minutes`` decides where one day ends and the next begins for this user."""
    offset = timedelta(minutes=utc_offset_minutes)

    def local_day(moment: datetime) -> date:
        return (moment + offset).date()

    attempts = db.execute(
        select(QuizAttempt.created_at, QuizAttempt.score, QuizAttempt.total, QuizAttempt.answers,
               Quiz.difficulty, Quiz.video_id)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .where(QuizAttempt.user_id == user_id, Quiz.user_id == user_id)
    ).all()
    reviews = Counter(local_day(m) for m in db.scalars(
        select(FlashcardReview.created_at).where(FlashcardReview.user_id == user_id)))
    decks = {row.video_id: row for row in db.execute(
        select(StudyGuide.video_id, func.count().label("total"),
               func.sum(case((Flashcard.due_at <= now, 1), else_=0)).label("due"),
               func.sum(case((Flashcard.box >= MASTERED_BOX, 1), else_=0)).label("mastered"))
        .join(StudyGuide, StudyGuide.id == Flashcard.guide_id)
        .where(Flashcard.user_id == user_id, StudyGuide.user_id == user_id)
        .group_by(StudyGuide.video_id)
    )}

    questions: Counter[date] = Counter()
    by_level: dict[Difficulty, list[float]] = defaultdict(list)
    by_video: dict[uuid.UUID, list[float]] = defaultdict(list)
    scores: list[float] = []
    for a in attempts:
        questions[local_day(a.created_at)] += sum(answer is not None for answer in a.answers)
        if not a.total:
            continue
        share = a.score / a.total
        scores.append(share)
        if a.difficulty:
            by_level[a.difficulty].append(share)
        if a.video_id:
            by_video[a.video_id].append(share)

    today = local_day(now)
    days = [today - timedelta(days=i) for i in reversed(range(ACTIVITY_DAYS))]
    active_days = {local_day(a.created_at) for a in attempts} | set(reviews)

    videos = []
    for video in db.scalars(select(Video).where(Video.user_id == user_id).order_by(Video.created_at.desc())):
        deck, video_scores = decks.get(video.id), by_video.get(video.id, [])
        if deck or video_scores:
            videos.append(VideoProgress(
                video_id=video.id, title=video.title, youtube_video_id=video.youtube_video_id,
                cards_total=deck.total if deck else 0, cards_due=deck.due if deck else 0,
                cards_mastered=deck.mastered if deck else 0, quiz_attempts=len(video_scores),
                best_percent=round(100 * max(video_scores)) if video_scores else None,
            ))
    videos.sort(key=lambda v: -v.cards_due)  # stable: newest first among equals

    return ProgressOut(
        streak_days=_streak(active_days, today),
        cards_total=sum(d.total for d in decks.values()),
        cards_due=sum(d.due for d in decks.values()),
        cards_mastered=sum(d.mastered for d in decks.values()),
        quiz_attempts=len(scores),
        average_percent=_percent(scores),
        activity=[ActivityDay(date=d, cards=reviews[d], questions=questions[d]) for d in days],
        levels=[LevelScore(difficulty=level, attempts=len(by_level[level]), average_percent=_percent(by_level[level]))
                for level in Difficulty if by_level[level]],
        videos=videos,
    )
