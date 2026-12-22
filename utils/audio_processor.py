"""Download YouTube audio, convert it to 16 kHz mono WAV and split it into chunks."""

from __future__ import annotations

import glob
import os
import subprocess

import yt_dlp

from core.config import get_settings
from core.exceptions import (
    AudioProcessingError,
    ProcessingLimitError,
    VideoAssistantError,
)
from core.logging_config import get_logger
from utils.validators import normalize_youtube_url

logger = get_logger(__name__)

ALLOWED_LOCAL_EXTENSIONS = {".mp3", ".wav", ".m4a", ".webm", ".mp4", ".ogg", ".flac"}


def _download_dir() -> str:
    path = get_settings().download_dir
    os.makedirs(path, exist_ok=True)
    return path


def _run_ffmpeg(args: list[str], error_message: str) -> None:
    """Run ffmpeg with an argument list (never through a shell)."""
    settings = get_settings()
    command = [settings.require_ffmpeg(), *args]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=settings.subprocess_timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioProcessingError(f"{error_message} (timed out).") from exc
    except OSError as exc:
        raise AudioProcessingError(f"{error_message}: could not run FFmpeg.") from exc

    if result.returncode != 0:
        logger.error("FFmpeg failed (%s): %s", error_message, result.stderr[-2000:])
        raise AudioProcessingError(error_message)


def check_video_limits(info: dict) -> None:
    """Raise ``ProcessingLimitError`` if the video breaks a configured limit."""
    settings = get_settings()

    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise ProcessingLimitError("Live streams and upcoming premieres are not supported.")

    duration = info.get("duration")
    if duration is None:
        raise ProcessingLimitError("Could not determine the video's duration.")

    if duration > settings.max_video_duration_seconds:
        raise ProcessingLimitError(
            f"Video is {duration // 60} minutes long; the limit is "
            f"{settings.max_video_duration_minutes} minutes."
        )


def download_audio_from_youtube(url: str) -> str:
    """Validate ``url``, check limits, download the audio and return the MP3 path."""
    return download_audio_with_info(url)[0]


def _video_metadata(info: dict) -> dict:
    return {
        "video_id": info.get("id"),
        "title": info.get("title"),
        "duration_seconds": info.get("duration"),
        "channel": info.get("channel") or info.get("uploader"),
    }


def download_audio_with_info(url: str) -> tuple[str, dict]:
    """Like ``download_audio_from_youtube`` but also returns video metadata."""
    settings = get_settings()
    url = normalize_youtube_url(url)

    ydl_opts = {
        "format": "bestaudio/best",
        # Use the video id, not the title, so filenames are safe and predictable.
        "outtmpl": os.path.join(_download_dir(), "%(id)s.%(ext)s"),
        "noplaylist": True,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
        "quiet": True,
        "no_warnings": True,
    }
    if settings.ffmpeg_bin_dir:
        ydl_opts["ffmpeg_location"] = settings.ffmpeg_bin_dir

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            # Check metadata first so we never download an over-limit video.
            info = ydl.extract_info(url, download=False)
            check_video_limits(info)

            logger.info("Downloading audio for video %s (%ss)", info.get("id"), info.get("duration"))
            info = ydl.extract_info(url, download=True)
            prepared = ydl.prepare_filename(info)
    except VideoAssistantError:
        raise
    except yt_dlp.utils.DownloadError as exc:
        raise AudioProcessingError(
            "Could not download this video. It may be private, age-restricted or unavailable."
        ) from exc

    audio_path = os.path.splitext(prepared)[0] + ".mp3"
    if not os.path.exists(audio_path):
        raise AudioProcessingError("Audio download finished but the MP3 file was not found.")
    return audio_path, _video_metadata(info)


def convert_to_wav(input_path: str) -> str:
    """Convert any audio file to 16 kHz mono WAV (what Whisper expects)."""
    output_path = os.path.splitext(input_path)[0] + ".wav"
    if os.path.abspath(output_path) == os.path.abspath(input_path):
        output_path = os.path.splitext(input_path)[0] + "_16k.wav"

    _run_ffmpeg(
        ["-i", input_path, "-ac", "1", "-ar", "16000", output_path, "-y"],
        "WAV conversion failed",
    )
    return output_path


def chunk_audio(input_path: str, chunk_length_minutes: int | None = None) -> list[str]:
    """Split a WAV file into fixed-length chunks and return their paths in order.

    Chunks are written to a folder dedicated to this input, and any chunks
    left over from a previous run are removed first, so stale audio from an
    earlier video is never transcribed.
    """
    if chunk_length_minutes is None:
        chunk_length_minutes = get_settings().chunk_length_minutes

    stem = os.path.splitext(os.path.basename(input_path))[0]
    output_folder = os.path.join(_download_dir(), "chunks", stem)
    os.makedirs(output_folder, exist_ok=True)

    for old in glob.glob(os.path.join(output_folder, "chunk_*.wav")):
        os.remove(old)

    _run_ffmpeg(
        [
            "-i", input_path,
            "-f", "segment",
            "-segment_time", str(chunk_length_minutes * 60),
            "-c", "copy",
            os.path.join(output_folder, "chunk_%03d.wav"),
            "-y",
        ],
        "Chunk generation failed",
    )

    return sorted(glob.glob(os.path.join(output_folder, "chunk_*.wav")))


def _wav_to_chunks(wav_path: str) -> list[str]:
    logger.info("Chunking audio")
    chunks = chunk_audio(wav_path)
    if not chunks:
        raise AudioProcessingError("No audio chunks were generated.")
    logger.info("Audio ready - %d chunk(s) generated", len(chunks))
    return chunks


def process_audio_from_youtube(url: str) -> list[str]:
    """Full pipeline for a YouTube URL: validate, download, convert, chunk."""
    audio_path = download_audio_from_youtube(url)
    wav_path = convert_to_wav(audio_path)
    return _wav_to_chunks(wav_path)


def process_audio_from_youtube_with_info(url: str) -> tuple[list[str], dict]:
    """Same as ``process_audio_from_youtube`` but also returns video metadata."""
    audio_path, metadata = download_audio_with_info(url)
    wav_path = convert_to_wav(audio_path)
    return _wav_to_chunks(wav_path), metadata


def process_local_audio(path: str) -> list[str]:
    """Full pipeline for a local audio/video file (CLI use only, not exposed in the UI)."""
    if not os.path.isfile(path):
        raise AudioProcessingError(f"File not found: {path}")
    if os.path.splitext(path)[1].lower() not in ALLOWED_LOCAL_EXTENSIONS:
        raise AudioProcessingError(
            "Unsupported file type. Allowed: " + ", ".join(sorted(ALLOWED_LOCAL_EXTENSIONS))
        )
    logger.info("Processing local audio file")
    wav_path = convert_to_wav(path)
    return _wav_to_chunks(wav_path)
