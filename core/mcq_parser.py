"""Parse the plain-text quiz produced by ``core.mcq_generator`` into structured questions.

Expected (but loosely enforced) format, repeated per question::

    Question: What is X?
    A) ...
    B) ...
    C) ...
    D) ...
    Correct Answer: B

Markdown bold, numbering ("Question 1:", "1."), and answers like "B) text" or
"Option B" are tolerated. Questions that can't be parsed fully are skipped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LETTERS = "ABCD"

_QUESTION_RE = re.compile(r"^(?:Q(?:uestion)?\s*\d*\s*[:.)-]|\d+\s*[.)])\s*(.*)$", re.I)
_OPTION_RE = re.compile(r"^\(?([A-D])[).:]\s*(.+)$", re.I)
_ANSWER_RE = re.compile(r"^(?:Correct\s+)?Answer\s*[:\-]?\s*(?:Option\s*)?\(?([A-D])\b", re.I)


@dataclass
class ParsedQuestion:
    prompt: str
    options: list[str]
    correct_option: int  # 0-3


def _clean(line: str) -> str:
    return line.replace("**", "").replace("__", "").strip().lstrip("#").strip()


def parse_mcq_text(text: str) -> list[ParsedQuestion]:
    questions: list[ParsedQuestion] = []
    prompt: str | None = None
    options: dict[str, str] = {}

    def flush(answer_letter: str | None) -> None:
        nonlocal prompt, options
        if prompt and answer_letter and all(l in options for l in LETTERS):
            questions.append(ParsedQuestion(
                prompt=prompt,
                options=[options[l] for l in LETTERS],
                correct_option=LETTERS.index(answer_letter),
            ))
        prompt, options = None, {}

    for raw in (text or "").splitlines():
        line = _clean(raw)
        if not line:
            continue

        answer = _ANSWER_RE.match(line)
        if answer:
            flush(answer.group(1).upper())
            continue

        option = _OPTION_RE.match(line)
        if option and prompt:
            options[option.group(1).upper()] = option.group(2).strip()
            continue

        question = _QUESTION_RE.match(line)
        if question:
            # "" means "Question:" was alone on its line; the text follows.
            prompt = question.group(1).strip()
            options = {}
            continue

        # Continuation of a prompt that wrapped onto the next line.
        if prompt is not None and not options:
            prompt = f"{prompt} {line}".strip()

    return questions
