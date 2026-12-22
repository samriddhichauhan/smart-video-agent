"""Background work functions. These run in the JobManager's thread pools,
never inside a request handler."""

from __future__ import annotations

from api.jobs import JobContext, WorkFn
from api.services import AIServices


def _store_transcript(ctx: JobContext, transcript: str) -> None:
    ctx.set_result(transcript=transcript, word_count=len(transcript.split()))


def transcription_work(services: AIServices, url: str, translate: bool) -> WorkFn:
    def work(ctx: JobContext) -> None:
        _store_transcript(ctx, services.transcribe_video(url, translate=translate, report=ctx.set_stage))
    return work


def video_pipeline_work(
    services: AIServices, url: str, translate: bool, summarize: bool, quiz: bool
) -> WorkFn:
    """Transcript first, then the optional summary and quiz.

    Each finished step is saved straight away, so if a later step fails the
    earlier results are still available.
    """
    def work(ctx: JobContext) -> None:
        transcript = services.transcribe_video(url, translate=translate, report=ctx.set_stage)
        _store_transcript(ctx, transcript)
        if summarize:
            ctx.set_stage("summarizing")
            ctx.set_result(summary=services.summarize(transcript))
        if quiz:
            ctx.set_stage("generating_quiz")
            ctx.set_result(quiz=services.generate_quiz(transcript))
    return work


def summary_work(services: AIServices, text: str) -> WorkFn:
    def work(ctx: JobContext) -> None:
        ctx.set_stage("summarizing")
        ctx.set_result(summary=services.summarize(text))
    return work


def quiz_work(services: AIServices, text: str) -> WorkFn:
    def work(ctx: JobContext) -> None:
        ctx.set_stage("generating_quiz")
        ctx.set_result(quiz=services.generate_quiz(text))
    return work
