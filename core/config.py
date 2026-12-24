"""Centralized configuration.

All settings are read from environment variables (optionally loaded from a
local ``.env`` file). Import ``get_settings()`` instead of calling
``os.getenv`` throughout the codebase.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv

from core.exceptions import ConfigurationError

# Load .env once, without overriding variables already set in the environment.
load_dotenv(override=False)


def _get_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(
            f"Environment variable {name} must be an integer, got {raw!r}."
        ) from exc
    if value < minimum:
        raise ConfigurationError(
            f"Environment variable {name} must be >= {minimum}, got {value}."
        )
    return value


def _get_str(name: str, default: str) -> str:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


@dataclass(frozen=True)
class Settings:
    # --- Secrets (never logged; excluded from repr) ---
    mistral_api_key: str | None = field(default=None, repr=False)

    # --- Models ---
    mistral_model: str = "mistral-small-latest"
    whisper_model: str = "small"

    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    # --- Paths ---
    ffmpeg_path: str | None = None
    download_dir: str = "downloads"
    vector_db_dir: str = "vector_store"

    # --- Processing limits ---
    max_video_duration_minutes: int = 60
    chunk_length_minutes: int = 10
    max_llm_input_chars: int = 120_000
    max_mcq_input_chars: int = 30_000
    subprocess_timeout_seconds: int = 900

    # --- API / background jobs ---
    media_workers: int = 1
    llm_workers: int = 2
    max_pending_jobs: int = 20
    max_active_jobs_per_user: int = 3

    # --- Database ---
    database_url: str | None = field(default=None, repr=False)  # may embed a password

    # --- Auth ---
    app_env: str = "development"
    jwt_secret_key: str | None = field(default=None, repr=False)
    jwt_issuer: str = "ai-video-assistant"
    access_token_minutes: int = 15
    refresh_token_days: int = 14

    # --- Logging ---
    log_level: str = "INFO"

    @property
    def max_video_duration_seconds(self) -> int:
        return self.max_video_duration_minutes * 60

    @property
    def ffmpeg_bin_dir(self) -> str | None:
        """Directory containing ffmpeg, as yt-dlp's ``ffmpeg_location`` expects."""
        if not self.ffmpeg_path:
            return None
        return os.path.dirname(self.ffmpeg_path) or None

    def require_ffmpeg(self) -> str:
        if not self.ffmpeg_path:
            raise ConfigurationError(
                "FFmpeg was not found. Install it and add it to PATH, "
                "or set FFMPEG_PATH in your .env file."
            )
        return self.ffmpeg_path

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    def require_database_url(self) -> str:
        if not self.database_url:
            raise ConfigurationError(
                "DATABASE_URL is not set. Example: "
                "postgresql+psycopg2://user:password@localhost:5432/video_assistant"
            )
        return self.database_url

    def require_mistral_api_key(self) -> str:
        if not self.mistral_api_key:
            raise ConfigurationError(
                "MISTRAL_API_KEY is not set. Add it to your .env file "
                "(see .env.example)."
            )
        return self.mistral_api_key


def _resolve_ffmpeg() -> str | None:
    configured = os.getenv("FFMPEG_PATH", "").strip()
    if configured:
        return configured
    return shutil.which("ffmpeg")


def load_settings() -> Settings:
    """Build a fresh ``Settings`` object from the current environment."""
    return Settings(
        mistral_api_key=os.getenv("MISTRAL_API_KEY") or None,
        mistral_model=_get_str("MISTRAL_MODEL", "mistral-small-latest"),
        whisper_model=_get_str("WHISPER_MODEL", "small"),
        embedding_model=_get_str("EMBEDDING_MODEL", Settings.embedding_model),
        ffmpeg_path=_resolve_ffmpeg(),
        download_dir=_get_str("DOWNLOAD_DIR", "downloads"),
        vector_db_dir=_get_str("VECTOR_DB_DIR", "vector_store"),
        max_video_duration_minutes=_get_int("MAX_VIDEO_DURATION_MINUTES", 60),
        chunk_length_minutes=_get_int("CHUNK_LENGTH_MINUTES", 10),
        max_llm_input_chars=_get_int("MAX_LLM_INPUT_CHARS", 120_000),
        max_mcq_input_chars=_get_int("MAX_MCQ_INPUT_CHARS", 30_000),
        subprocess_timeout_seconds=_get_int("SUBPROCESS_TIMEOUT_SECONDS", 900),
        media_workers=_get_int("MEDIA_WORKERS", 1),
        llm_workers=_get_int("LLM_WORKERS", 2),
        max_pending_jobs=_get_int("MAX_PENDING_JOBS", 20),
        max_active_jobs_per_user=_get_int("MAX_ACTIVE_JOBS_PER_USER", 3),
        database_url=os.getenv("DATABASE_URL") or None,
        app_env=_get_str("APP_ENV", "development").lower(),
        jwt_secret_key=os.getenv("JWT_SECRET_KEY") or None,
        jwt_issuer=_get_str("JWT_ISSUER", "ai-video-assistant"),
        access_token_minutes=_get_int("ACCESS_TOKEN_MINUTES", 15),
        refresh_token_days=_get_int("REFRESH_TOKEN_DAYS", 14),
        log_level=_get_str("LOG_LEVEL", "INFO").upper(),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings."""
    return load_settings()
