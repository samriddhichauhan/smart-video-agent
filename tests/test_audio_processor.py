import os
import subprocess
from types import SimpleNamespace

import pytest
import yt_dlp

from core.exceptions import (
    AudioProcessingError,
    ConfigurationError,
    InvalidURLError,
    ProcessingLimitError,
)
from utils import audio_processor as ap

VID = "dQw4w9WgXcQ"


# ---------- limits ----------

def test_limits_ok():
    ap.check_video_limits({"duration": 600})


def test_limits_too_long(set_env):
    set_env(MAX_VIDEO_DURATION_MINUTES="5")
    with pytest.raises(ProcessingLimitError, match="limit is 5 minutes"):
        ap.check_video_limits({"duration": 301})


@pytest.mark.parametrize("info", [
    {"duration": 60, "is_live": True},
    {"duration": 60, "live_status": "is_upcoming"},
    {},
])
def test_limits_rejects_live_and_unknown(info):
    with pytest.raises(ProcessingLimitError):
        ap.check_video_limits(info)


# ---------- download ----------

class FakeYDL:
    """Stand-in for yt_dlp.YoutubeDL that records calls."""
    instances = []

    def __init__(self, opts, info=None):
        self.opts = opts
        self.info = info or {"id": VID, "duration": 120}
        self.calls = []
        FakeYDL.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download):
        self.calls.append((url, download))
        if download:
            path = self.prepare_filename(self.info).rsplit(".", 1)[0] + ".mp3"
            open(path, "wb").close()
        return self.info

    def prepare_filename(self, info):
        return os.path.join(os.path.dirname(self.opts["outtmpl"]), f"{info['id']}.webm")


@pytest.fixture
def fake_ydl(monkeypatch):
    FakeYDL.instances = []
    state = {"info": None}
    monkeypatch.setattr(ap.yt_dlp, "YoutubeDL", lambda opts: FakeYDL(opts, state["info"]))
    return state


def test_download_rejects_invalid_url_before_network(fake_ydl):
    with pytest.raises(InvalidURLError):
        ap.download_audio_from_youtube("https://example.com/video")
    assert FakeYDL.instances == []


def test_download_checks_limits_before_downloading(fake_ydl, set_env):
    set_env(MAX_VIDEO_DURATION_MINUTES="1")
    fake_ydl["info"] = {"id": VID, "duration": 3600}
    with pytest.raises(ProcessingLimitError):
        ap.download_audio_from_youtube(f"https://youtu.be/{VID}")
    # Only the metadata call happened; nothing was downloaded.
    assert FakeYDL.instances[0].calls == [(f"https://www.youtube.com/watch?v={VID}", False)]


def test_download_success(fake_ydl):
    path = ap.download_audio_from_youtube(f"https://youtu.be/{VID}?si=track&list=PL1")
    assert path.endswith(f"{VID}.mp3")
    assert os.path.exists(path)
    ydl = FakeYDL.instances[0]
    assert ydl.opts["noplaylist"] is True
    assert "%(id)s" in ydl.opts["outtmpl"]
    # Normalized URL is used (playlist / tracking params stripped).
    assert ydl.calls[-1] == (f"https://www.youtube.com/watch?v={VID}", True)


def test_download_error_wrapped(monkeypatch):
    class Boom(FakeYDL):
        def extract_info(self, url, download):
            raise yt_dlp.utils.DownloadError("private video")
    monkeypatch.setattr(ap.yt_dlp, "YoutubeDL", lambda opts: Boom(opts))
    with pytest.raises(AudioProcessingError, match="Could not download"):
        ap.download_audio_from_youtube(f"https://youtu.be/{VID}")


# ---------- ffmpeg ----------

def test_ffmpeg_uses_arg_list_and_timeout(monkeypatch):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(ap.subprocess, "run", fake_run)
    out = ap.convert_to_wav("some/file.mp3")
    assert out.endswith("file.wav")
    assert isinstance(seen["cmd"], list)
    assert seen["cmd"][0] == "ffmpeg-test-binary"
    assert "shell" not in seen["kwargs"]
    assert seen["kwargs"]["timeout"] > 0


def test_convert_wav_input_does_not_overwrite_itself(monkeypatch):
    monkeypatch.setattr(ap.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stderr=""))
    assert ap.convert_to_wav("clip.wav").endswith("clip_16k.wav")


def test_ffmpeg_failure_raises(monkeypatch):
    monkeypatch.setattr(ap.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stderr="bad"))
    with pytest.raises(AudioProcessingError, match="WAV conversion failed"):
        ap.convert_to_wav("x.mp3")


def test_ffmpeg_timeout_raises(monkeypatch):
    def fake_run(*a, **k):
        raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=1)
    monkeypatch.setattr(ap.subprocess, "run", fake_run)
    with pytest.raises(AudioProcessingError, match="timed out"):
        ap.convert_to_wav("x.mp3")


def test_ffmpeg_missing_raises(monkeypatch, set_env):
    monkeypatch.delenv("FFMPEG_PATH")
    monkeypatch.setattr("core.config.shutil.which", lambda _: None)
    set_env()
    with pytest.raises(ConfigurationError):
        ap.convert_to_wav("x.mp3")


# ---------- chunking ----------

def _fake_segmenter(n_chunks):
    def fake_run(cmd, **kwargs):
        pattern = cmd[-2]
        for i in reversed(range(n_chunks)):  # create out of order on purpose
            open(pattern % i, "wb").close()
        return SimpleNamespace(returncode=0, stderr="")
    return fake_run


def test_chunks_sorted_and_stale_removed(monkeypatch):
    monkeypatch.setattr(ap.subprocess, "run", _fake_segmenter(5))
    first = ap.chunk_audio("video.wav")
    assert len(first) == 5

    # A shorter second run must not include chunks 2-4 from the first run.
    monkeypatch.setattr(ap.subprocess, "run", _fake_segmenter(2))
    second = ap.chunk_audio("video.wav")
    assert [os.path.basename(p) for p in second] == ["chunk_000.wav", "chunk_001.wav"]


def test_chunks_isolated_per_input(monkeypatch):
    monkeypatch.setattr(ap.subprocess, "run", _fake_segmenter(1))
    a = ap.chunk_audio("a.wav")
    b = ap.chunk_audio("b.wav")
    assert os.path.dirname(a[0]) != os.path.dirname(b[0])


def test_chunk_length_from_settings(monkeypatch, set_env):
    set_env(CHUNK_LENGTH_MINUTES="3")
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        open(cmd[-2] % 0, "wb").close()
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(ap.subprocess, "run", fake_run)
    ap.chunk_audio("v.wav")
    assert seen["cmd"][seen["cmd"].index("-segment_time") + 1] == "180"


def test_process_raises_when_no_chunks(monkeypatch):
    monkeypatch.setattr(ap, "download_audio_from_youtube", lambda url: "a.mp3")
    monkeypatch.setattr(ap, "convert_to_wav", lambda p: "a.wav")
    monkeypatch.setattr(ap, "chunk_audio", lambda p: [])
    with pytest.raises(AudioProcessingError, match="No audio chunks"):
        ap.process_audio_from_youtube(f"https://youtu.be/{VID}")


def test_process_youtube_rejects_local_path():
    with pytest.raises(InvalidURLError):
        ap.process_audio_from_youtube(r"C:\Windows\System32\drivers\etc\hosts")


# ---------- local files ----------

def test_local_missing_file():
    with pytest.raises(AudioProcessingError, match="not found"):
        ap.process_local_audio("does-not-exist.mp3")


def test_local_bad_extension(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("x")
    with pytest.raises(AudioProcessingError, match="Unsupported"):
        ap.process_local_audio(str(f))


def test_local_ok(tmp_path, monkeypatch):
    f = tmp_path / "talk.mp3"
    f.write_bytes(b"")
    monkeypatch.setattr(ap, "convert_to_wav", lambda p: "talk.wav")
    monkeypatch.setattr(ap, "chunk_audio", lambda p: ["c0.wav"])
    assert ap.process_local_audio(str(f)) == ["c0.wav"]
