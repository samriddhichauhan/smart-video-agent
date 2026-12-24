"""Quality gates for retrieval and hallucination checks, on the real embedding model.

Skipped if the model isn't downloaded, unless RUN_EVALS=1 (then it is downloaded).
"""

import os

import pytest

from core.config import Settings


def _model_available() -> bool:
    if os.getenv("RUN_EVALS") == "1":
        return True
    from huggingface_hub import try_to_load_from_cache
    return isinstance(try_to_load_from_cache(Settings.embedding_model, "model.safetensors"), str)


pytestmark = pytest.mark.skipif(not _model_available(), reason="embedding model not downloaded; set RUN_EVALS=1")


@pytest.fixture(scope="module")
def chat():
    from evals.run import build_chat
    return build_chat()


def test_retrieval_quality(chat):
    from evals.run import evaluate_retrieval
    r = evaluate_retrieval(chat)
    assert r["context_recall"] == 1.0, r["missed"]  # the model always gets the right passage
    assert r["recall@3"] >= 0.95
    assert r["recall@1"] >= 0.75
    assert r["mrr@5"] >= 0.85
    assert r["blocked_before_llm"] >= 3


def test_hallucination_checks(chat):
    from evals.run import evaluate_grounding
    r = evaluate_grounding(chat)
    assert r["accuracy"] == 1.0, r["wrong"]


@pytest.mark.parametrize("transcript,answer,times", [
    # A real answer that used to jump to 0:00, because that line also names the elephants.
    (["Alright, so here we are, one of the elephants.",
      "The cool thing about these guys is that they have really, really, really long trunks.",
      "And that's cool.", "And that's pretty much all there is to say."],
     "The cool thing about elephants is that they have really, really, really long trunks [1].", [4.0]),
    # Paraphrased and in another language, where no words are shared.
    (["सूरज की गर्मी से समुद्र और नदियों का पानी भाप बनकर ऊपर उठता है।",
      "ऊपर हवा ठंडी होती है, इसलिए भाप छोटी-छोटी बूंदों में बदल जाती है और बादल बनते हैं।",
      "बारिश का कुछ पानी जमीन के अंदर चला जाता है, जिसे भूजल कहते हैं।"],
     "The sun's heat turns sea water into vapour [1]. Clouds form when it cools into droplets [1]. "
     "Some rain becomes groundwater [1].", [0.0, 4.0, 8.0]),
])
def test_citations_jump_to_the_right_line(chat, transcript, answer, times):
    from core.transcriber import Segment
    from core.transcript_index import chunk_segments
    segments = [Segment(i * 4.0, i * 4.0 + 4, t) for i, t in enumerate(transcript)]
    _, citations = chat._cite_lines(answer, chunk_segments(segments), segments)
    assert [c["start_seconds"] for c in citations] == times
