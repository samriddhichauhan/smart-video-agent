"""High-level workflows shared by the Streamlit app and CLI scripts."""

from __future__ import annotations

from core.transcriber import transcribe_chunks
from utils.audio_processor import process_audio_from_youtube


def transcribe_youtube(url: str, translate: bool = False) -> str:
    """Download a YouTube video's audio and return its transcript.

    With ``translate=True`` Whisper translates the speech (e.g. Hindi) to English.
    """
    chunks = process_audio_from_youtube(url)
    return transcribe_chunks(chunks, translate=translate)


def save_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)
