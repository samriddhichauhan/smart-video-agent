import pytest

from core import timestamp_transcriber as tt
from core import transcriber as tr
from core.exceptions import TranscriptionError


class FakeModel:
    def __init__(self, fail_on=()):
        self.fail_on = set(fail_on)
        self.calls = []

    def transcribe(self, path, task="transcribe", fp16=True):
        self.calls.append((path, task, fp16))
        if path in self.fail_on:
            raise RuntimeError("decode error")
        return {
            "text": f" text of {path} ",
            "segments": [{"start": 0.0, "text": "hi"}, {"start": 75.9, "text": "there"}],
        }


@pytest.fixture
def model(monkeypatch):
    m = FakeModel()
    monkeypatch.setattr(tr, "_model", m)
    return m


def test_transcribe_chunks_in_order(model):
    out = tr.transcribe_chunks(["a.wav", "b.wav"])
    assert out == "text of a.wav\ntext of b.wav"
    assert [c[1] for c in model.calls] == ["transcribe", "transcribe"]
    assert all(c[2] is False for c in model.calls)


def test_translate_task(model):
    tr.transcribe_chunks(["a.wav"], translate=True)
    assert model.calls[0][1] == "translate"


def test_partial_failure_skips_chunk(model):
    model.fail_on = {"b.wav"}
    assert tr.transcribe_chunks(["a.wav", "b.wav", "c.wav"]) == "text of a.wav\ntext of c.wav"


def test_all_chunks_fail_raises(model):
    model.fail_on = {"a.wav", "b.wav"}
    with pytest.raises(TranscriptionError):
        tr.transcribe_chunks(["a.wav", "b.wav"])


def test_empty_chunk_list_raises(model):
    with pytest.raises(TranscriptionError):
        tr.transcribe_chunks([])


def test_model_loaded_once(monkeypatch, set_env):
    import sys
    import types

    set_env(WHISPER_MODEL="tiny")
    loads = []
    fake_whisper = types.SimpleNamespace(load_model=lambda name: loads.append(name) or FakeModel())
    monkeypatch.setitem(sys.modules, "whisper", fake_whisper)
    monkeypatch.setattr(tr, "_model", None)
    tr.load_model()
    tr.load_model()
    assert loads == ["tiny"]


@pytest.mark.parametrize("seconds,expected", [
    (0, "00:00"), (5.9, "00:05"), (75, "01:15"), (3599, "59:59"), (3661, "1:01:01"),
])
def test_format_timestamp(seconds, expected):
    assert tt.format_timestamp(seconds) == expected


def test_transcribe_with_timestamps_uses_shared_model(model):
    assert tt.transcribe_with_timestamps("a.wav") == "[00:00] hi\n[01:15] there\n"


def test_detailed_segments_are_offset_per_chunk(model, set_env):
    set_env(CHUNK_LENGTH_MINUTES="10")
    result = tr.transcribe_chunks_detailed(["a.wav", "b.wav"])
    # FakeModel returns segments at 0.0 and 75.9s for each chunk; chunk 2 starts at 600s.
    assert [s.start for s in result.segments] == [0.0, 75.9, 600.0, 675.9]
    assert all(s.end >= s.start for s in result.segments)
    assert result.text == "text of a.wav\ntext of b.wav"


def test_detailed_skips_failed_chunk_but_keeps_offsets(model):
    model.fail_on = {"a.wav"}
    result = tr.transcribe_chunks_detailed(["a.wav", "b.wav"], chunk_length_seconds=100)
    assert [s.start for s in result.segments] == [100.0, 175.9]


def test_translation_language_is_english(model):
    assert tr.transcribe_chunks_detailed(["a.wav"], translate=True).language == "en"
