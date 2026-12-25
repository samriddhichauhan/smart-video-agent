"""Database models.

Ownership model (used for authorization):

* Top-level private resources carry ``user_id`` directly: videos, summaries,
  quizzes, quiz attempts, study guides, flashcards, flashcard reviews, chat
  sessions, saved videos, processing jobs.
* Child rows are owned through their parent: transcripts and segments via
  ``videos.user_id``, questions via ``quizzes.user_id``, chat messages via
  ``chat_sessions.user_id``.

Every query for a private resource goes through ``db.repository`` helpers that
filter on the owner, so a user can never load another user's rows.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base, CreatedAt, Timestamps, UTCDateTime, UUIDPrimaryKey, utcnow


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    # Stored as VARCHAR + CHECK constraint: portable, and easy to extend in migrations.
    return Enum(
        cls, name=name, native_enum=False, create_constraint=True, length=32,
        values_callable=lambda e: [m.value for m in e],
    )


class JobType(str, enum.Enum):
    video = "video"
    transcription = "transcription"
    translation = "translation"
    summary = "summary"
    quiz = "quiz"
    study_guide = "study_guide"


class JobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class Difficulty(str, enum.Enum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class ChatRole(str, enum.Enum):
    user = "user"
    assistant = "assistant"
    system = "system"


FK_USER = "users.id"


# ---------------------------------------------------------------- auth

class User(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Access tokens issued before this instant are rejected ("log out everywhere").
    tokens_valid_after: Mapped[datetime | None] = mapped_column(UTCDateTime)

    videos: Mapped[list["Video"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)

    __table_args__ = (
        # Emails are normalized to lowercase before insert, so a plain unique index suffices.
        Index("uq_users_email", "email", unique=True),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )


class RefreshToken(UUIDPrimaryKey, CreatedAt, Base):
    """Opaque refresh tokens. Only a SHA-256 hash is stored, never the token."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # All tokens produced by rotating one login share a family; reuse of a
    # rotated token revokes the whole family (refresh-token theft detection).
    family_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    user_agent: Mapped[str | None] = mapped_column(String(255))

    user: Mapped[User] = relationship(back_populates="refresh_tokens")

    __table_args__ = (
        Index("uq_refresh_tokens_token_hash", "token_hash", unique=True),
        Index("ix_refresh_tokens_user_id", "user_id"),
        Index("ix_refresh_tokens_family_id", "family_id"),
    )


class RevokedAccessToken(Base):
    """Deny-list of access-token ids (``jti``) revoked by logout, kept until expiry."""

    __tablename__ = "revoked_access_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)

    __table_args__ = (
        Index("ix_revoked_access_tokens_expires_at", "expires_at"),
        Index("ix_revoked_access_tokens_user_id", "user_id"),
    )


# ---------------------------------------------------------------- videos & transcripts

class Video(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "videos"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    youtube_video_id: Mapped[str] = mapped_column(String(11), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    channel: Mapped[str | None] = mapped_column(String(255))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)

    user: Mapped[User] = relationship(back_populates="videos")
    transcripts: Mapped[list["Transcript"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", passive_deletes=True,
        order_by="Transcript.created_at",
    )
    summaries: Mapped[list["Summary"]] = relationship(back_populates="video", passive_deletes=True)
    quizzes: Mapped[list["Quiz"]] = relationship(back_populates="video", passive_deletes=True)

    __table_args__ = (
        UniqueConstraint("user_id", "youtube_video_id", name="uq_videos_user_id_youtube_video_id"),
        Index("ix_videos_user_id_created_at", "user_id", "created_at"),
        CheckConstraint("duration_seconds IS NULL OR duration_seconds >= 0", name="duration_non_negative"),
        CheckConstraint("length(youtube_video_id) = 11", name="youtube_id_length"),
    )


class Transcript(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "transcripts"

    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False)
    language: Mapped[str | None] = mapped_column(String(16))
    is_translation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_name: Mapped[str | None] = mapped_column(String(64))

    video: Mapped[Video] = relationship(back_populates="transcripts")
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="transcript", cascade="all, delete-orphan", passive_deletes=True,
        order_by="TranscriptSegment.position",
    )

    __table_args__ = (
        Index("ix_transcripts_video_id", "video_id"),
        CheckConstraint("word_count >= 0", name="word_count_non_negative"),
    )


class TranscriptSegment(UUIDPrimaryKey, Base):
    __tablename__ = "transcript_segments"

    transcript_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)

    transcript: Mapped[Transcript] = relationship(back_populates="segments")

    __table_args__ = (
        UniqueConstraint("transcript_id", "position", name="uq_transcript_segments_transcript_id_position"),
        CheckConstraint("start_seconds >= 0", name="start_non_negative"),
        CheckConstraint("end_seconds >= start_seconds", name="end_after_start"),
        CheckConstraint("position >= 0", name="position_non_negative"),
    )


# ---------------------------------------------------------------- summaries & quizzes

class Summary(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "summaries"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    video_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    transcript_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transcripts.id", ondelete="SET NULL"))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    target_words: Mapped[int | None] = mapped_column(Integer)  # requested length; null = standard summary
    model_name: Mapped[str | None] = mapped_column(String(64))

    video: Mapped[Video | None] = relationship(back_populates="summaries")

    __table_args__ = (
        Index("ix_summaries_user_id_created_at", "user_id", "created_at"),
        Index("ix_summaries_video_id", "video_id"),
        Index("ix_summaries_transcript_id", "transcript_id"),
        CheckConstraint("target_words IS NULL OR target_words > 0", name="target_words_positive"),
    )


class Quiz(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "quizzes"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    video_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    transcript_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transcripts.id", ondelete="SET NULL"))
    title: Mapped[str | None] = mapped_column(String(255))
    # Null for quizzes made before levels existed.
    difficulty: Mapped[Difficulty | None] = mapped_column(_enum(Difficulty, "difficulty"))
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)  # exact LLM output, also shown in Streamlit
    model_name: Mapped[str | None] = mapped_column(String(64))

    video: Mapped[Video | None] = relationship(back_populates="quizzes")
    questions: Mapped[list["QuizQuestion"]] = relationship(
        back_populates="quiz", cascade="all, delete-orphan", passive_deletes=True,
        order_by="QuizQuestion.position",
    )
    attempts: Mapped[list["QuizAttempt"]] = relationship(back_populates="quiz", cascade="all, delete-orphan", passive_deletes=True)

    __table_args__ = (
        Index("ix_quizzes_user_id_created_at", "user_id", "created_at"),
        Index("ix_quizzes_video_id", "video_id"),
        Index("ix_quizzes_transcript_id", "transcript_id"),
    )


class QuizQuestion(UUIDPrimaryKey, Base):
    __tablename__ = "quiz_questions"

    quiz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    correct_option: Mapped[int] = mapped_column(Integer, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)

    quiz: Mapped[Quiz] = relationship(back_populates="questions")

    __table_args__ = (
        UniqueConstraint("quiz_id", "position", name="uq_quiz_questions_quiz_id_position"),
        CheckConstraint("correct_option >= 0 AND correct_option <= 9", name="correct_option_range"),
        CheckConstraint("position >= 0", name="position_non_negative"),
    )


class QuizAttempt(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "quiz_attempts"

    quiz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    answers: Mapped[list[int | None]] = mapped_column(JSON, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)

    quiz: Mapped[Quiz] = relationship(back_populates="attempts")

    __table_args__ = (
        Index("ix_quiz_attempts_user_id_quiz_id", "user_id", "quiz_id"),
        Index("ix_quiz_attempts_quiz_id", "quiz_id"),
        CheckConstraint("total >= 0 AND score >= 0 AND score <= total", name="score_range"),
    )


# ---------------------------------------------------------------- study guides & flashcards

class StudyGuide(UUIDPrimaryKey, CreatedAt, Base):
    """Learning material for one transcript. Writing a new version replaces it."""

    __tablename__ = "study_guides"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False)
    transcript_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False)
    chapters: Mapped[list[dict]] = mapped_column(JSON, nullable=False)     # title, start_seconds, summary
    takeaways: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    notes: Mapped[list[dict]] = mapped_column(JSON, nullable=False)        # heading, points
    definitions: Mapped[list[dict]] = mapped_column(JSON, nullable=False)  # term, definition
    formulas: Mapped[list[dict]] = mapped_column(JSON, nullable=False)     # name, formula, explanation
    model_name: Mapped[str | None] = mapped_column(String(64))

    flashcards: Mapped[list["Flashcard"]] = relationship(
        back_populates="guide", cascade="all, delete-orphan", passive_deletes=True, order_by="Flashcard.position",
    )

    __table_args__ = (
        UniqueConstraint("transcript_id", name="uq_study_guides_transcript_id"),
        Index("ix_study_guides_user_id", "user_id"),
        Index("ix_study_guides_video_id", "video_id"),
    )


class Flashcard(UUIDPrimaryKey, Base):
    """A card and its revision state (see ``core.revision``)."""

    __tablename__ = "flashcards"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    guide_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("study_guides.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    front: Mapped[str] = mapped_column(Text, nullable=False)
    back: Mapped[str] = mapped_column(Text, nullable=False)
    box: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    due_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utcnow)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    guide: Mapped[StudyGuide] = relationship(back_populates="flashcards")

    __table_args__ = (
        UniqueConstraint("guide_id", "position", name="uq_flashcards_guide_id_position"),
        Index("ix_flashcards_user_id_due_at", "user_id", "due_at"),
        CheckConstraint("box >= 0 AND box <= 5", name="box_range"),
        CheckConstraint("review_count >= 0", name="review_count_non_negative"),
    )


class FlashcardReview(UUIDPrimaryKey, CreatedAt, Base):
    """History for the progress page. Kept when the card is replaced or deleted."""

    __tablename__ = "flashcard_reviews"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    flashcard_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("flashcards.id", ondelete="SET NULL"))
    rating: Mapped[str] = mapped_column(String(8), nullable=False)

    __table_args__ = (
        Index("ix_flashcard_reviews_user_id_created_at", "user_id", "created_at"),
        Index("ix_flashcard_reviews_flashcard_id", "flashcard_id"),
        CheckConstraint("rating IN ('again', 'good', 'easy')", name="rating"),
    )


# ---------------------------------------------------------------- chat

class ChatSession(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "chat_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str | None] = mapped_column(String(200))

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", passive_deletes=True,
        order_by="ChatMessage.created_at",
    )

    __table_args__ = (
        Index("ix_chat_sessions_user_id_updated_at", "user_id", "updated_at"),
        Index("ix_chat_sessions_video_id", "video_id"),
    )


class ChatMessage(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "chat_messages"

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[ChatRole] = mapped_column(_enum(ChatRole, "chat_role"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Answers only. No foreign key: this just says which transcript the citations'
    # chunk numbers refer to, and the message outlives that transcript.
    transcript_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    citations: Mapped[list[dict] | None] = mapped_column(JSON)
    grounding: Mapped[str | None] = mapped_column(String(16))  # grounded | unverified | not_found

    session: Mapped[ChatSession] = relationship(back_populates="messages")

    __table_args__ = (Index("ix_chat_messages_session_id_created_at", "session_id", "created_at"),)


# ---------------------------------------------------------------- saved videos

class SavedVideo(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "saved_videos"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), nullable=False)
    note: Mapped[str | None] = mapped_column(String(1000))

    video: Mapped[Video] = relationship()

    __table_args__ = (
        UniqueConstraint("user_id", "video_id", name="uq_saved_videos_user_id_video_id"),
        Index("ix_saved_videos_video_id", "video_id"),
    )


# ---------------------------------------------------------------- processing jobs

class ProcessingJob(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "processing_jobs"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FK_USER, ondelete="CASCADE"), nullable=False)
    type: Mapped[JobType] = mapped_column(_enum(JobType, "job_type"), nullable=False)
    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus, "job_status"), nullable=False, default=JobStatus.queued)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    input: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(1000))
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    # Results produced by the job (any may be null).
    video_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("videos.id", ondelete="SET NULL"))
    transcript_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transcripts.id", ondelete="SET NULL"))
    summary_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("summaries.id", ondelete="SET NULL"))
    quiz_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("quizzes.id", ondelete="SET NULL"))
    study_guide_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("study_guides.id", ondelete="SET NULL"))

    transcript: Mapped[Transcript | None] = relationship()
    summary: Mapped[Summary | None] = relationship()
    quiz: Mapped[Quiz | None] = relationship()

    __table_args__ = (
        Index("ix_processing_jobs_user_id_created_at", "user_id", "created_at"),
        Index("ix_processing_jobs_status", "status"),
        # FK indexes keep ON DELETE SET NULL fast when results are deleted.
        Index("ix_processing_jobs_video_id", "video_id"),
        Index("ix_processing_jobs_transcript_id", "transcript_id"),
        Index("ix_processing_jobs_summary_id", "summary_id"),
        Index("ix_processing_jobs_quiz_id", "quiz_id"),
        Index("ix_processing_jobs_study_guide_id", "study_guide_id"),
    )

    @property
    def is_active(self) -> bool:
        return self.status in (JobStatus.queued, JobStatus.running)
