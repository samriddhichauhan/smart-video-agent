"""Checks that an answer is backed by the transcript excerpts it was written from.

No second LLM call: each sentence must be close in meaning to an excerpt or one of its
lines, and every number must appear there. This catches invented topics and wrong figures. It does NOT
catch everything, e.g. a sentence that negates or swaps what an excerpt says.
Thresholds come from ``evals/`` (run ``python -m evals.run`` after changing models).
"""

from __future__ import annotations

import re

from langchain_core.embeddings import Embeddings

SUPPORT_THRESHOLD = 0.65
CITATION_RE = re.compile(r"\[(\d+)\]")

_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+|\n+")
_DIGITS = re.compile(r"\d+(?:[.,]\d+)*")
_LIST_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+", re.M)
# "The video doesn't say when" is a statement about the video, not from it.
_ABOUT_GAPS = re.compile(r"\b(video|transcript|speaker|excerpts?)\b.*\b(not|n't|n’t|never)\b", re.I)

_SMALL = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000}


def plain(text: str) -> str:
    """Answer text without citations, list markers or Markdown emphasis."""
    return _LIST_MARKER.sub("", CITATION_RE.sub("", text)).replace("**", "").replace("`", "")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_END.split(plain(text)) if len(s.split()) >= 4]


def _digit_numbers(text: str) -> set[float]:
    found = set()
    for raw in _DIGITS.findall(text):
        try:
            found.add(float(raw.replace(",", "")))
        except ValueError:  # e.g. a version number such as 1.2.3
            continue
    return found


def _word_numbers(text: str) -> set[float]:
    """Numbers written as English words: "twenty five" gives 25 (and 20 and 5)."""
    found: set[float] = set()
    total = current = 0
    for word in [*re.findall(r"[a-z]+|[,.;]", text.lower()), ""]:
        if word in _SMALL or word in _TENS:
            value = _SMALL.get(word, _TENS.get(word, 0))
            found.add(float(value))
            current = current + value if current and current % 10 == 0 and value < 10 or current >= 100 else value
        elif word in _SCALES and current:
            current *= _SCALES[word]
            if _SCALES[word] >= 1000:
                total, current = total + current, 0
        elif word != "and" and (current or total):
            found.add(float(total + current))
            total = current = 0
        if current or total:
            found.add(float(total + current))
    return found


def unsupported_numbers(answer: str, sources: list[str]) -> set[float]:
    source = " . ".join(sources)
    # Number words are only understood in English, so don't judge other languages.
    if sum(c.isascii() for c in source) < 0.8 * len(source):
        return set()
    answer = plain(answer)
    # Small number words ("one of them") are rarely figures.
    claimed = _digit_numbers(answer) | {n for n in _word_numbers(answer) if n >= 10}
    return claimed - _digit_numbers(source) - _word_numbers(source)


def similarities(embeddings: Embeddings, queries: list[str], texts: list[str]) -> list[list[float]]:
    """Cosine similarity of every query to every text (vectors are normalized)."""
    if not queries or not texts:
        return [[] for _ in queries]
    vectors = embeddings.embed_documents([*queries, *texts])
    left, right = vectors[:len(queries)], vectors[len(queries):]
    return [[sum(a * b for a, b in zip(q, t)) for t in right] for q in left]


def is_grounded(answer: str, sources: list[str], embeddings: Embeddings, threshold: float = SUPPORT_THRESHOLD) -> bool:
    """True if the answer cites something and every checkable sentence is supported."""
    if not CITATION_RE.search(answer) or unsupported_numbers(answer, sources):
        return False
    claims = [s for s in sentences(answer) if not _ABOUT_GAPS.search(s)]
    return all(max(row) >= threshold for row in similarities(embeddings, claims, sources))
