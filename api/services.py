"""AI service layer used by the API.

Thin adapters over the existing modules (audio processing, Whisper, Mistral) so
the API never duplicates their logic. Routes receive an ``AIServices`` instance
through dependency injection, which lets tests swap in fakes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import TYPE_CHECKING, Callable, Protocol

from core.config import get_settings
from core.exceptions import ConfigurationError
from core.study_guide import StudyGuideContent
from core.transcriber import Segment

if TYPE_CHECKING:
    from core.chat_with_video import VideoChat

StageReporter = Callable[[str], None]


def _noop(_: str) -> None:
    pass


@dataclass
class VideoTranscription:
    text: str
    segments: list[Segment] = field(default_factory=list)
    language: str | None = None
    metadata: dict = field(default_factory=dict)  # title, duration_seconds, channel


class AIServices(Protocol):
    whisper_model: str
    llm_model: str

    @property
    def video_chat(self) -> "VideoChat": ...
    def transcribe_video(self, url: str, translate: bool = False, report: StageReporter = _noop) -> VideoTranscription: ...
    def summarize(self, text: str, target_words: int | None = None) -> str: ...
    def generate_quiz(self, text: str, difficulty: str = "medium") -> str: ...
    def generate_study_guide(self, segments: list[Segment], text: str) -> StudyGuideContent: ...
    def readiness_checks(self) -> dict[str, bool]: ...


class DefaultAIServices:
    """Production implementation backed by the project's core modules."""

    def __init__(self) -> None:
        self._video_chat: VideoChat | None = None
        self._lock = Lock()

    @property
    def video_chat(self) -> "VideoChat":
        # Built on first use, so the API starts without opening the vector store.
        with self._lock:
            if self._video_chat is None:
                from core.chat_with_video import build_video_chat

                self._video_chat = build_video_chat()
            return self._video_chat

    @property
    def whisper_model(self) -> str:
        return get_settings().whisper_model

    @property
    def llm_model(self) -> str:
        return get_settings().mistral_model

    def transcribe_video(self, url: str, translate: bool = False, report: StageReporter = _noop) -> VideoTranscription:
        # Imported lazily so the API starts fast; Whisper/torch load on first use.
        from core.transcriber import transcribe_chunks_detailed
        from utils.audio_processor import process_audio_from_youtube_with_info

        report("downloading")
        chunks, metadata = process_audio_from_youtube_with_info(url)
        report("translating" if translate else "transcribing")
        result = transcribe_chunks_detailed(chunks, translate=translate)
        return VideoTranscription(result.text, result.segments, result.language, metadata)

    def summarize(self, text: str, target_words: int | None = None) -> str:
        from core.summarizer import summarize_transcript

        return summarize_transcript(text, target_words)

    def generate_quiz(self, text: str, difficulty: str = "medium") -> str:
        from core.mcq_generator import generate_mcqs

        return generate_mcqs(text, difficulty)

    def generate_study_guide(self, segments: list[Segment], text: str) -> StudyGuideContent:
        from core.study_guide import generate_study_guide

        return generate_study_guide(segments, text)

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
