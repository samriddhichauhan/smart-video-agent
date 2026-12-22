"""Speech-to-text with OpenAI Whisper."""

from __future__ import annotations

from dataclasses import dataclass, field

from core.config import get_settings
from core.exceptions import TranscriptionError
from core.logging_config import get_logger

logger = get_logger(__name__)

# Global cached model (loading Whisper is slow, so do it once per process).
_model = None


def load_model():
    global _model

    if _model is None:
        import whisper  # imported lazily: pulls in torch, which is slow to load

        model_name = get_settings().whisper_model
        logger.info("Loading Whisper model: %s", model_name)
        _model = whisper.load_model(model_name)
        logger.info("Whisper model loaded")

    return _model


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptResult:
    text: str
    segments: list[Segment] = field(default_factory=list)
    language: str | None = None


def transcribe_chunk_detailed(chunk_path: str, translate: bool = False) -> dict:
    """Run Whisper on one chunk and return its raw result (text, segments, language)."""
    model = load_model()
    task = "translate" if translate else "transcribe"
    return model.transcribe(chunk_path, task=task, fp16=False)


def transcribe_chunk(chunk_path: str, translate: bool = False) -> str:
    """Transcribe (or translate to English) a single audio chunk."""
    return transcribe_chunk_detailed(chunk_path, translate)["text"]


def transcribe_chunks_detailed(
    chunks: list[str],
    translate: bool = False,
    chunk_length_seconds: float | None = None,
) -> TranscriptResult:
    """Transcribe chunks in order, keeping timestamped segments.

    Segment times are shifted by each chunk's offset (``index * chunk length``),
    so they are relative to the start of the whole video. A failing chunk is
    logged and skipped; if every chunk fails a ``TranscriptionError`` is raised.
    """
    if not chunks:
        raise TranscriptionError("There is no audio to transcribe.")
    if chunk_length_seconds is None:
        chunk_length_seconds = get_settings().chunk_length_minutes * 60

    texts: list[str] = []
    segments: list[Segment] = []
    language: str | None = None
    failures = 0

    for i, chunk in enumerate(chunks):
        logger.info("Transcribing chunk %d/%d", i + 1, len(chunks))
        try:
            result = transcribe_chunk_detailed(chunk, translate)
        except Exception:
            failures += 1
            logger.exception("Error transcribing chunk %d/%d", i + 1, len(chunks))
            continue

        texts.append(result.get("text", "").strip())
        language = language or result.get("language")
        offset = i * chunk_length_seconds
        for seg in result.get("segments") or []:
            text = (seg.get("text") or "").strip()
            if text:
                segments.append(Segment(
                    start=round(offset + float(seg["start"]), 3),
                    end=round(offset + float(seg.get("end", seg["start"])), 3),
                    text=text,
                ))

    if failures == len(chunks):
        raise TranscriptionError("Transcription failed for every audio chunk.")
    if failures:
        logger.warning("%d of %d chunk(s) failed and were skipped", failures, len(chunks))

    return TranscriptResult(
        text="\n".join(t for t in texts if t).strip(),
        segments=segments,
        language="en" if translate else language,
    )


def transcribe_chunks(chunks: list[str], translate: bool = False) -> str:
    """Transcribe multiple chunks in order and join the text (used by Streamlit/CLI)."""
    return transcribe_chunks_detailed(chunks, translate).text
