"""AI service layer used by the API.

Thin adapters over the existing modules (audio processing, Whisper, Mistral) so
the API never duplicates their logic. Routes receive an ``AIServices`` instance
through dependency injection, which lets tests swap in fakes.
"""

from __future__ import annotations

from typing import Callable, Protocol

from core.config import get_settings
from core.exceptions import ConfigurationError

StageReporter = Callable[[str], None]


def _noop(_: str) -> None:
    pass


class AIServices(Protocol):
    def transcribe_video(self, url: str, translate: bool = False, report: StageReporter = _noop) -> str: ...
    def summarize(self, text: str) -> str: ...
    def generate_quiz(self, text: str) -> str: ...
    def readiness_checks(self) -> dict[str, bool]: ...


class DefaultAIServices:
    """Production implementation backed by the project's core modules."""

    def transcribe_video(self, url: str, translate: bool = False, report: StageReporter = _noop) -> str:
        # Imported lazily so the API starts fast; Whisper/torch load on first use.
        from core.transcriber import transcribe_chunks
        from utils.audio_processor import process_audio_from_youtube

        report("downloading")
        chunks = process_audio_from_youtube(url)
        report("translating" if translate else "transcribing")
        return transcribe_chunks(chunks, translate=translate)

    def summarize(self, text: str) -> str:
        from core.summarizer import summarize_transcript

        return summarize_transcript(text)

    def generate_quiz(self, text: str) -> str:
        from core.mcq_generator import generate_mcqs

        return generate_mcqs(text)

    def readiness_checks(self) -> dict[str, bool]:
        settings = get_settings()
        try:
            settings.require_ffmpeg()
            ffmpeg_ok = True
        except ConfigurationError:
            ffmpeg_ok = False
        return {
            "ffmpeg": ffmpeg_ok,
            "mistral_api_key": bool(settings.mistral_api_key),
        }
