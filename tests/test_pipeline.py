from core import pipeline


def test_transcribe_youtube_wires_steps(monkeypatch):
    calls = {}
    monkeypatch.setattr(pipeline, "process_audio_from_youtube", lambda url: calls.setdefault("url", url) and ["c0.wav"])
    monkeypatch.setattr(
        pipeline, "transcribe_chunks",
        lambda chunks, translate=False: f"{chunks}|{translate}",
    )
    assert pipeline.transcribe_youtube("U", translate=True) == "['c0.wav']|True"
    assert calls["url"] == "U"


def test_save_text_utf8(tmp_path):
    p = tmp_path / "out.txt"
    pipeline.save_text(str(p), "नमस्ते")
    assert p.read_text(encoding="utf-8") == "नमस्ते"
