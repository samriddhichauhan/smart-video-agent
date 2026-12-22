import pytest

from core.config import get_settings
from core.exceptions import ConfigurationError


def test_defaults():
    s = get_settings()
    assert s.mistral_model == "mistral-small-latest"
    assert s.whisper_model == "small"
    assert s.max_video_duration_minutes == 60
    assert s.max_video_duration_seconds == 3600
    assert s.chunk_length_minutes == 10
    assert s.log_level == "INFO"
    assert s.mistral_api_key is None


def test_env_overrides(set_env):
    s = set_env(WHISPER_MODEL="base", MAX_VIDEO_DURATION_MINUTES="15", LOG_LEVEL="debug")
    assert s.whisper_model == "base"
    assert s.max_video_duration_seconds == 900
    assert s.log_level == "DEBUG"


@pytest.mark.parametrize("value", ["abc", "1.5", "0", "-3"])
def test_invalid_int_rejected(set_env, value):
    with pytest.raises(ConfigurationError):
        set_env(MAX_VIDEO_DURATION_MINUTES=value)


def test_api_key_not_in_repr(set_env):
    s = set_env(MISTRAL_API_KEY="sk-super-secret-value-123")
    assert "sk-super-secret-value-123" not in repr(s)
    assert "sk-super-secret-value-123" not in str(s)
    assert s.require_mistral_api_key() == "sk-super-secret-value-123"


def test_missing_api_key_raises():
    with pytest.raises(ConfigurationError, match="MISTRAL_API_KEY"):
        get_settings().require_mistral_api_key()


def test_missing_ffmpeg_raises(monkeypatch, set_env):
    monkeypatch.delenv("FFMPEG_PATH")
    monkeypatch.setattr("core.config.shutil.which", lambda _: None)
    s = set_env()
    with pytest.raises(ConfigurationError, match="FFmpeg"):
        s.require_ffmpeg()


def test_ffmpeg_bin_dir(set_env):
    s = set_env(FFMPEG_PATH="/opt/ffmpeg/bin/ffmpeg")
    assert s.ffmpeg_bin_dir.replace("\\", "/") == "/opt/ffmpeg/bin"
