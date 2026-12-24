"""Measures retrieval and answer quality on ``dataset.json``.

    python -m evals.run              # retrieval + hallucination checks: local, free
    python -m evals.run --answers    # also asks Mistral (slow on low rate limits)

The set is small and hand-written, and the thresholds were chosen on it. Treat the
numbers as a regression check, not as a measure of quality on real videos.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from core.chat_with_video import MIN_SCORE, Answer, Turn, VideoChat
from core.config import get_settings
from core.exceptions import LLMError
from core.grounding import is_grounded
from core.transcriber import Segment
from core.transcript_index import SentenceTransformerEmbeddings, TranscriptIndex

DATASET = json.loads((Path(__file__).parent / "dataset.json").read_text(encoding="utf-8"))
USER = "eval"


def segments_of(name: str) -> list[Segment]:
    return [Segment(**s) for s in DATASET["transcripts"][name]["segments"]]


def build_chat(llm_factory=None) -> VideoChat:
    model = get_settings().embedding_model
    return VideoChat(TranscriptIndex(SentenceTransformerEmbeddings(model), model), llm_factory)


def history_of(case: dict) -> list[Turn]:
    return [Turn("user", case["previous"])] if "previous" in case else []


def covers(document, wanted: list[int]) -> bool:
    return any(document.metadata["first"] <= s <= document.metadata["last"] for s in wanted)


def evaluate_retrieval(chat: VideoChat) -> dict:
    chunks = {name: chat.index_transcript(USER, name, name, segments_of(name), "") for name in DATASET["transcripts"]}
    answerable = [q for q in DATASET["questions"] if q["segments"]]
    unrelated = [q for q in DATASET["questions"] if not q["segments"]]
    top1 = top3 = found = 0
    reciprocal = 0.0
    missed = []
    for q in answerable:
        # Ranking of the search itself (follow-ups search with the previous question).
        query = f"{q['previous']} {q['question']}" if "previous" in q else q["question"]
        ranks = [i for i, h in enumerate(chat.index.search(USER, q["transcript"], query, 5), 1) if covers(h.document, q["segments"])]
        rank = ranks[0] if ranks else None
        top1 += rank == 1
        top3 += rank is not None and rank <= 3
        reciprocal += 1 / rank if rank else 0
        # What the model would actually be given.
        excerpts = chat.retrieve(USER, q["transcript"], chunks[q["transcript"]], q["question"], history_of(q))
        if any(covers(d, q["segments"]) for d in excerpts):
            found += 1
        else:
            missed.append(q["question"])
    blocked = sum(not chat.retrieve(USER, q["transcript"], chunks[q["transcript"]], q["question"]) for q in unrelated)
    n = len(answerable)
    return {"questions": n, "recall@1": top1 / n, "recall@3": top3 / n, "mrr@5": reciprocal / n,
            "context_recall": found / n, "missed": missed,
            "unanswerable": len(unrelated), "blocked_before_llm": blocked}


def evaluate_grounding(chat: VideoChat) -> dict:
    wrong = []
    for c in DATASET["claims"]:
        lines = segments_of(c["transcript"])
        texts = [lines[i].text for i in c["segments"]]
        if is_grounded(f"{c['claim']} [1]", [" ".join(texts), *texts], chat.index.embeddings) != c["supported"]:
            wrong.append(c["claim"])
    return {"claims": len(DATASET["claims"]), "accuracy": 1 - len(wrong) / len(DATASET["claims"]), "wrong": wrong}


# A mix of direct, cross-language, follow-up, tempting-but-absent and unrelated questions.
ANSWER_CASES = ["Why do leaves look green?", "How long should a commit message be?", "How are clouds formed?",
                "How do I fix it?", "Who discovered photosynthesis?", "How much does GitHub cost?"]


def evaluate_answers(pause: float) -> list[dict]:
    from core.llm import get_llm

    chat = build_chat(lambda: get_llm(timeout=60, max_retries=1))
    rows = []
    for text in ANSWER_CASES:
        q = next(q for q in DATASET["questions"] if q["question"] == text)
        for attempt in range(3):
            try:
                *_, answer = chat.stream(USER, q["transcript"], q["transcript"], segments_of(q["transcript"]), "",
                                         q["question"], history_of(q))
                break
            except LLMError as exc:
                if attempt == 2:
                    raise
                print(f"  waiting: {exc.user_message}", file=sys.stderr)
                time.sleep(30)
        assert isinstance(answer, Answer)
        times = [c["start_seconds"] for c in answer.citations]
        lines = segments_of(q["transcript"])
        wanted = {lines[i].start for i in q["segments"]}
        ok = (answer.grounding == "not_found") if not q["segments"] else (
            answer.grounding == "grounded" and bool(wanted & set(times)))
        # An answer in the wrong script means the reply-language rule was ignored.
        if q["question"].isascii() and sum(c.isascii() for c in answer.content) < 0.8 * len(answer.content):
            ok = False
        rows.append({"question": text, "ok": ok, "grounding": answer.grounding, "times": times, "answer": answer.content})
        time.sleep(pause)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--answers", action="store_true", help="also evaluate real Mistral answers")
    parser.add_argument("--pause", type=float, default=0, help="seconds between Mistral calls")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    chat = build_chat()
    print(f"model: {get_settings().embedding_model}  min score: {MIN_SCORE}")
    print("retrieval:", json.dumps(evaluate_retrieval(chat), ensure_ascii=False, indent=2))
    print("grounding:", json.dumps(evaluate_grounding(chat), ensure_ascii=False, indent=2))
    if args.answers:
        print(f"answers ({get_settings().mistral_model}):")
        rows = evaluate_answers(args.pause)
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return 0 if all(r["ok"] for r in rows) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
