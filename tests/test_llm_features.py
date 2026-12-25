import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from core import llm, mcq_generator, summarizer
from core.exceptions import ConfigurationError, LLMError, ProcessingLimitError


class RecordingLLM(FakeListChatModel):
    prompts: list = []

    def _call(self, messages, *args, **kwargs):
        self.prompts.append(messages)
        return super()._call(messages, *args, **kwargs)


@pytest.fixture
def fake_llm(monkeypatch):
    model = RecordingLLM(responses=["chunk summary"] * 50 + ["FINAL"], prompts=[])

    def factory(*a, **k):
        return model

    monkeypatch.setattr(summarizer, "get_llm", factory)
    monkeypatch.setattr(mcq_generator, "get_llm", factory)
    return model


def test_get_llm_requires_key():
    with pytest.raises(ConfigurationError):
        llm.get_llm()


def test_get_llm_uses_settings(set_env):
    set_env(MISTRAL_API_KEY="test-key-not-real-123", MISTRAL_MODEL="mistral-tiny")
    model = llm.get_llm()
    assert model.model == "mistral-tiny"


def test_split_transcript():
    chunks = summarizer.split_transcript("word " * 1000)
    assert len(chunks) > 1
    assert all(len(c) <= 1000 for c in chunks)


def test_summarize_transcript_map_reduce(fake_llm):
    text = "sentence about AI. " * 200
    n_chunks = len(summarizer.split_transcript(text))
    fake_llm.responses = ["chunk summary"] * n_chunks + ["FINAL"]
    assert summarizer.summarize_transcript(text) == "FINAL"
    assert len(fake_llm.prompts) == n_chunks + 1


def test_summarize_rejects_empty(fake_llm):
    with pytest.raises(LLMError):
        summarizer.summarize_transcript("   ")


def test_summarize_enforces_limit(fake_llm, set_env):
    set_env(MAX_LLM_INPUT_CHARS="100")
    with pytest.raises(ProcessingLimitError):
        summarizer.summarize_transcript("x" * 101)
    assert fake_llm.prompts == []


def test_summarize_wraps_api_errors(monkeypatch):
    class Broken(FakeListChatModel):
        def _call(self, *a, **k):
            raise RuntimeError("503 from API")
    monkeypatch.setattr(summarizer, "get_llm", lambda *a, **k: Broken(responses=["x"]))
    with pytest.raises(LLMError):
        summarizer.summarize_transcript("some transcript text")


def test_summarize_transcript_file(fake_llm, tmp_path):
    src = tmp_path / "t.txt"
    out = tmp_path / "s.txt"
    src.write_text("short transcript", encoding="utf-8")
    fake_llm.responses = ["chunk", "FINAL"]
    assert summarizer.summarize_transcript_file(str(src), str(out)) == "FINAL"
    assert out.read_text(encoding="utf-8") == "FINAL"


def test_generate_mcqs(fake_llm):
    fake_llm.responses = ["Question: ..."]
    assert mcq_generator.generate_mcqs("Transcript about Python.") == "Question: ..."
    assert "Transcript about Python." in str(fake_llm.prompts[0])


def test_generate_mcqs_truncates_long_input(fake_llm, set_env):
    set_env(MAX_MCQ_INPUT_CHARS="50")
    fake_llm.responses = ["ok"]
    mcq_generator.generate_mcqs("A" * 50 + "TAIL_SHOULD_BE_CUT")
    assert "TAIL_SHOULD_BE_CUT" not in str(fake_llm.prompts[0])


def test_generate_mcqs_rejects_empty(fake_llm):
    with pytest.raises(LLMError):
        mcq_generator.generate_mcqs("")


def test_summary_length_reaches_the_final_prompt(fake_llm):
    fake_llm.responses = ["chunk", "FINAL"]
    assert summarizer.summarize_transcript("short transcript", target_words=120) == "FINAL"
    assert "120 words" in str(fake_llm.prompts[1])


def test_quiz_levels_use_different_prompts(fake_llm):
    fake_llm.responses = ["ok"]
    for level in ("easy", "medium", "hard"):
        mcq_generator.generate_mcqs("text", level)
    assert ["Easy:" in str(p) for p in fake_llm.prompts] == [True, False, False]
    assert "Hard:" in str(fake_llm.prompts[2])
    with pytest.raises(KeyError):
        mcq_generator.generate_mcqs("text", "impossible")


def test_rate_limit_is_explained():
    class Limited(Exception):
        response = type("R", (), {"status_code": 429})()
    assert "request limit" in llm.llm_error(Limited(), "Failed.").user_message
    assert llm.llm_error(RuntimeError(), "Failed.").user_message == "Failed."


def test_quiz_working_is_removed(fake_llm):
    question = "**Question 1:** Why?\n{}A) x\nB) y\nC) z\nD) w\n**Correct Answer: B**\nExplanation: The solution is y.\n\n"
    fake_llm.responses = [question.format("**Solution:** It is y\nbecause of A.\n") * 2]
    assert mcq_generator.generate_mcqs("text") == question.format("") * 2
