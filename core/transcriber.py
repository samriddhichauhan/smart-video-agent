"""Speech-to-text with OpenAI Whisper."""

from __future__ import annotations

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


def transcribe_chunk(chunk_path: str, translate: bool = False) -> str:
    """Transcribe (or translate to English) a single audio chunk."""
    model = load_model()
    task = "translate" if translate else "transcribe"
    result = model.transcribe(chunk_path, task=task, fp16=False)
    return result["text"]


def transcribe_chunks(chunks: list[str], translate: bool = False) -> str:
    """Transcribe multiple chunks in order and join the text.

    A failing chunk is logged and skipped so one bad segment doesn't lose
    the whole video, but if every chunk fails a ``TranscriptionError`` is raised.
    """
    if not chunks:
        raise TranscriptionError("There is no audio to transcribe.")

    parts: list[str] = []
    failures = 0

    for i, chunk in enumerate(chunks, start=1):
        logger.info("Transcribing chunk %d/%d", i, len(chunks))
        try:
            parts.append(transcribe_chunk(chunk, translate).strip())
        except Exception:
            failures += 1
            logger.exception("Error transcribing chunk %d/%d", i, len(chunks))

    if failures == len(chunks):
        raise TranscriptionError("Transcription failed for every audio chunk.")
    if failures:
        logger.warning("%d of %d chunk(s) failed and were skipped", failures, len(chunks))

    return "\n".join(p for p in parts if p).strip()
