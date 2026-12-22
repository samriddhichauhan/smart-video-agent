import os

import pytest

from core import config

# Never let a test talk to a real API with a real key.
SETTINGS_ENV_VARS = [
    "MISTRAL_API_KEY", "MISTRAL_MODEL", "WHISPER_MODEL", "FFMPEG_PATH",
    "DOWNLOAD_DIR", "MAX_VIDEO_DURATION_MINUTES", "CHUNK_LENGTH_MINUTES",
    "MAX_LLM_INPUT_CHARS", "MAX_MCQ_INPUT_CHARS", "SUBPROCESS_TIMEOUT_SECONDS",
    "LOG_LEVEL",
]


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch, tmp_path):
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.setenv("FFMPEG_PATH", "ffmpeg-test-binary")
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


@pytest.fixture
def set_env(monkeypatch):
    """Set env vars and refresh the cached settings."""
    def _set(**values):
        for key, value in values.items():
            monkeypatch.setenv(key, str(value))
        config.get_settings.cache_clear()
        return config.get_settings()
    return _set
