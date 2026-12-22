"""Transcription with [MM:SS] timestamps per segment."""

from __future__ import annotations

from core.transcriber import load_model


def format_timestamp(seconds: float) -> str:
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    mins, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def format_segments(segments: list[dict]) -> str:
    return "".join(
        f"[{format_timestamp(seg['start'])}] {seg['text']}\n" for seg in segments
    )


def transcribe_with_timestamps(audio_file: str) -> str:
    # Reuses the shared, lazily loaded Whisper model instead of loading a
    # second copy at import time.
    result = load_model().transcribe(audio_file, fp16=False)
    return format_segments(result["segments"])
