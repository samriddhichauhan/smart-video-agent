"""Database-level validation: constraints, uniqueness and cascades."""

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from db.models import (
    ChatMessage, ChatSession, ProcessingJob, Quiz, QuizAttempt, QuizQuestion, SavedVideo,
    Summary, Transcript, TranscriptSegment, User, Video, JobType,
)


@pytest.fixture
def db(session_factory):
    with session_factory() as s:
        yield s


def make_user(db, email="u@example.com"):
    u = User(email=email, password_hash="$argon2id$fake")
    db.add(u)
    db.commit()
    return u


def make_video(db, user, yt="dQw4w9WgXcQ"):
    v = Video(user_id=user.id, youtube_video_id=yt, url=f"https://www.youtube.com/watch?v={yt}")
    db.add(v)
    db.commit()
    return v


def expect_integrity_error(db, obj):
    db.add(obj)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_email_unique(db):
    make_user(db, "a@example.com")
    expect_integrity_error(db, User(email="a@example.com", password_hash="x"))


def test_email_must_be_lowercase(db):
    expect_integrity_error(db, User(email="Mixed@Example.com", password_hash="x"))


def test_video_unique_per_user_but_not_across_users(db):
    a, b = make_user(db, "a@example.com"), make_user(db, "b@example.com")
    make_video(db, a)
    make_video(db, b)  # fine: different user
    expect_integrity_error(db, Video(user_id=a.id, youtube_video_id="dQw4w9WgXcQ", url="x"))


def test_video_constraints(db):
    u = make_user(db)
    expect_integrity_error(db, Video(user_id=u.id, youtube_video_id="short", url="x"))
    expect_integrity_error(db, Video(user_id=u.id, youtube_video_id="dQw4w9WgXcQ", url="x", duration_seconds=-1))


def test_foreign_keys_enforced(db):
    expect_integrity_error(db, Video(user_id=uuid.uuid4(), youtube_video_id="dQw4w9WgXcQ", url="x"))


def test_segment_constraints(db):
    v = make_video(db, make_user(db))
    t = Transcript(video_id=v.id, text="hi", word_count=1)
    db.add(t)
    db.commit()
    expect_integrity_error(db, TranscriptSegment(transcript_id=t.id, position=0, start_seconds=5, end_seconds=1, text="x"))
    expect_integrity_error(db, TranscriptSegment(transcript_id=t.id, position=0, start_seconds=-1, end_seconds=1, text="x"))
    db.add(TranscriptSegment(transcript_id=t.id, position=0, start_seconds=0, end_seconds=1, text="x"))
    db.commit()
    expect_integrity_error(db, TranscriptSegment(transcript_id=t.id, position=0, start_seconds=1, end_seconds=2, text="y"))


def test_quiz_attempt_score_constraint(db):
    u = make_user(db)
    q = Quiz(user_id=u.id, raw_text="x")
    db.add(q)
    db.commit()
    expect_integrity_error(db, QuizAttempt(quiz_id=q.id, user_id=u.id, answers=[], score=3, total=2))


def test_enum_values_enforced(db):
    from sqlalchemy import text
    u = make_user(db)
    with pytest.raises(IntegrityError):
        db.execute(text(
            "INSERT INTO processing_jobs (id, user_id, type, status, stage, input, created_at) "
            "VALUES (:id, :uid, 'bogus', 'queued', 'queued', '{}', CURRENT_TIMESTAMP)"
        ), {"id": uuid.uuid4().hex, "uid": u.id.hex})
    db.rollback()


def test_saved_video_unique(db):
    u = make_user(db)
    v = make_video(db, u)
    db.add(SavedVideo(user_id=u.id, video_id=v.id))
    db.commit()
    expect_integrity_error(db, SavedVideo(user_id=u.id, video_id=v.id))


def test_deleting_user_cascades_everything(db):
    u = make_user(db)
    v = make_video(db, u)
    t = Transcript(video_id=v.id, text="hi", word_count=1,
                   segments=[TranscriptSegment(position=0, start_seconds=0, end_seconds=1, text="hi")])
    q = Quiz(user_id=u.id, video_id=v.id, raw_text="x",
             questions=[QuizQuestion(position=0, prompt="p", options=["a", "b", "c", "d"], correct_option=0)])
    s = ChatSession(user_id=u.id, video_id=v.id, messages=[ChatMessage(role="user", content="hi")])
    db.add_all([t, q, s, Summary(user_id=u.id, video_id=v.id, content="s"),
                SavedVideo(user_id=u.id, video_id=v.id),
                ProcessingJob(user_id=u.id, type=JobType.video, input={})])
    db.commit()
    db.add(QuizAttempt(quiz_id=q.id, user_id=u.id, answers=[0], score=1, total=1))
    db.commit()

    db.delete(u)
    db.commit()
    for model in (Video, Transcript, TranscriptSegment, Quiz, QuizQuestion, QuizAttempt,
                  ChatSession, ChatMessage, Summary, SavedVideo, ProcessingJob):
        assert db.scalar(select(func.count()).select_from(model)) == 0, model.__name__


def test_timestamps_are_timezone_aware(db):
    u = make_user(db)
    db.expire_all()
    u = db.get(User, u.id)
    assert u.created_at.tzinfo is not None
