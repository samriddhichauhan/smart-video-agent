"""Background work functions. They run in the JobManager's thread pools,
never inside a request handler, and persist their results to the database."""

from __future__ import annotations

import uuid

from sqlalchemy import delete
from sqlalchemy.orm import Session

from api.jobs import JobContext, WorkFn
from api.repository import get_or_create_video
from api.services import AIServices, VideoTranscription
from core.logging_config import get_logger
from core.mcq_parser import parse_mcq_text
from core.study_guide import StudyGuideContent
from core.transcriber import Segment
from db.models import Difficulty, Flashcard, Quiz, QuizQuestion, StudyGuide, Summary, Transcript, TranscriptSegment


logger = get_logger(__name__)


def index_for_chat(services: AIServices, user_id, transcript: Transcript, result: VideoTranscription) -> None:
    """Index now so the first question is fast. If it fails, chat indexes on demand."""
    try:
        services.video_chat.index_transcript(
            user_id, transcript.id, transcript.video_id, result.segments, result.text)
    except Exception:
        logger.exception("Could not index transcript %s for chat", transcript.id)


# ---------------------------------------------------------------- persistence helpers

def save_transcription(
    db: Session, user_id: uuid.UUID, youtube_id: str, url: str,
    result: VideoTranscription, translate: bool, model_name: str,
) -> Transcript:
    video = get_or_create_video(db, user_id, youtube_id, url, result.metadata)
    transcript = Transcript(
        video=video,
        language=result.language,
        is_translation=translate,
        text=result.text,
        word_count=len(result.text.split()),
        model_name=model_name,
        segments=[
            TranscriptSegment(
                position=i,
                start_seconds=max(0.0, seg.start),
                end_seconds=max(seg.start, seg.end, 0.0),
                text=seg.text,
            )
            for i, seg in enumerate(result.segments)
        ],
    )
    db.add(transcript)
    db.flush()
    return transcript


def save_summary(db: Session, user_id, content: str, model_name: str, video_id=None, transcript_id=None,
                 target_words: int | None = None) -> Summary:
    summary = Summary(user_id=user_id, video_id=video_id, transcript_id=transcript_id,
                      content=content, target_words=target_words, model_name=model_name)
    db.add(summary)
    db.flush()
    return summary


def save_quiz(db: Session, user_id, raw_text: str, model_name: str, video_id=None, transcript_id=None,
              title: str | None = None, difficulty: Difficulty = Difficulty.medium) -> Quiz:
    quiz = Quiz(
        user_id=user_id, video_id=video_id, transcript_id=transcript_id,
        title=(title or None) and title[:255], difficulty=difficulty, raw_text=raw_text, model_name=model_name,
        questions=[
            QuizQuestion(position=i, prompt=q.prompt, options=q.options, correct_option=q.correct_option,
                         explanation=q.explanation)
            for i, q in enumerate(parse_mcq_text(raw_text))
        ],
    )
    db.add(quiz)
    db.flush()
    return quiz


def save_study_guide(db: Session, user_id, content: StudyGuideContent, model_name: str, video_id, transcript_id) -> StudyGuide:
    """Store a guide, replacing the transcript's previous one along with its flashcards."""
    db.execute(delete(StudyGuide).where(StudyGuide.transcript_id == transcript_id, StudyGuide.user_id == user_id))
    guide = StudyGuide(
        user_id=user_id, video_id=video_id, transcript_id=transcript_id, model_name=model_name,
        chapters=content.chapters, takeaways=content.takeaways, notes=content.notes,
        definitions=content.definitions, formulas=content.formulas,
        flashcards=[Flashcard(user_id=user_id, position=i, front=card["front"], back=card["back"])
                    for i, card in enumerate(content.flashcards)],
    )
    db.add(guide)
    db.flush()
    return guide


# ---------------------------------------------------------------- work functions

def transcription_work(services: AIServices, url: str, youtube_id: str, translate: bool) -> WorkFn:
    def work(ctx: JobContext) -> None:
        result = services.transcribe_video(url, translate=translate, report=ctx.set_stage)
        with ctx.session() as db:
            t = save_transcription(db, ctx.user_id, youtube_id, url, result, translate, services.whisper_model)
            ctx.link(db, video_id=t.video_id, transcript_id=t.id)
        index_for_chat(services, ctx.user_id, t, result)
    return work


def video_pipeline_work(
    services: AIServices, url: str, youtube_id: str, translate: bool, summarize: bool, quiz: bool,
    study_guide: bool = False,
) -> WorkFn:
    """Transcript first, then the optional summary, quiz and study guide.

    Each step is committed as soon as it finishes, so if a later step fails the
    earlier results are kept and linked to the job.
    """
    def work(ctx: JobContext) -> None:
        result = services.transcribe_video(url, translate=translate, report=ctx.set_stage)
        with ctx.session() as db:
            t = save_transcription(db, ctx.user_id, youtube_id, url, result, translate, services.whisper_model)
            ctx.link(db, video_id=t.video_id, transcript_id=t.id)
            video_id, transcript_id, title = t.video_id, t.id, t.video.title
        index_for_chat(services, ctx.user_id, t, result)

        if summarize:
            ctx.set_stage("summarizing")
            content = services.summarize(result.text)
            with ctx.session() as db:
                s = save_summary(db, ctx.user_id, content, services.llm_model, video_id, transcript_id)
                ctx.link(db, summary_id=s.id)

        if quiz:
            ctx.set_stage("generating_quiz")
            raw = services.generate_quiz(result.text)
            with ctx.session() as db:
                q = save_quiz(db, ctx.user_id, raw, services.llm_model, video_id, transcript_id, title)
                ctx.link(db, quiz_id=q.id)

        if study_guide:
            ctx.set_stage("writing_notes")
            guide = services.generate_study_guide(result.segments, result.text)
            with ctx.session() as db:
                g = save_study_guide(db, ctx.user_id, guide, services.llm_model, video_id, transcript_id)
                ctx.link(db, study_guide_id=g.id)
    return work


def summary_work(services: AIServices, text: str, video_id=None, transcript_id=None,
                 target_words: int | None = None) -> WorkFn:
    def work(ctx: JobContext) -> None:
        ctx.set_stage("summarizing")
        content = services.summarize(text, target_words)
        with ctx.session() as db:
            s = save_summary(db, ctx.user_id, content, services.llm_model, video_id, transcript_id, target_words)
            ctx.link(db, summary_id=s.id, video_id=video_id, transcript_id=transcript_id)
    return work


def quiz_work(services: AIServices, text: str, video_id=None, transcript_id=None,
              difficulty: Difficulty = Difficulty.medium) -> WorkFn:
    def work(ctx: JobContext) -> None:
        ctx.set_stage("generating_quiz")
        raw = services.generate_quiz(text, difficulty.value)
        with ctx.session() as db:
            q = save_quiz(db, ctx.user_id, raw, services.llm_model, video_id, transcript_id, difficulty=difficulty)
            ctx.link(db, quiz_id=q.id, video_id=video_id, transcript_id=transcript_id)
    return work


def study_guide_work(services: AIServices, segments: list[Segment], text: str, video_id, transcript_id) -> WorkFn:
    def work(ctx: JobContext) -> None:
        ctx.set_stage("writing_notes")
        content = services.generate_study_guide(segments, text)
        with ctx.session() as db:
            g = save_study_guide(db, ctx.user_id, content, services.llm_model, video_id, transcript_id)
            ctx.link(db, study_guide_id=g.id, video_id=video_id, transcript_id=transcript_id)
    return work
