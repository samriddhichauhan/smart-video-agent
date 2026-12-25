"""Parse the plain-text quiz produced by ``core.mcq_generator`` into structured questions.

Expected (but loosely enforced) format, repeated per question::

    Question: What is X?
    A) ...
    B) ...
    C) ...
    D) ...
    Correct Answer: B
    Explanation: ...   (optional, may wrap onto more lines)

Markdown bold, numbering ("Question 1:", "1."), and answers like "B) text" or
"Option B" are tolerated. Questions that can't be parsed fully are skipped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LETTERS = "ABCD"

_QUESTION_RE = re.compile(r"^(?:Q(?:uestion)?\s*\d*\s*[:.)-]|\d+\s*[.)])\s*(.*)$", re.I)
_OPTION_RE = re.compile(r"^\(?([A-D])[).:]\s*(.+)$", re.I)
_EXPLANATION_RE = re.compile(r"^Explanation\s*[:\-]\s*(.*)$", re.I)
_ANSWER_RE = re.compile(r"^(?:Correct\s+)?Answer\s*[:\-]?\s*(?:Option\s*)?\(?([A-D])\b", re.I)


@dataclass
class ParsedQuestion:
    prompt: str
    options: list[str]
    correct_option: int  # 0-3
    explanation: str | None = None


def _clean(line: str) -> str:
    return line.replace("**", "").replace("__", "").strip().lstrip("#").strip()


def parse_mcq_text(text: str) -> list[ParsedQuestion]:
    questions: list[ParsedQuestion] = []
    prompt: str | None = None
    options: dict[str, str] = {}
    finished: ParsedQuestion | None = None  # the question just answered; an explanation may follow
    explaining = False

    for raw in (text or "").splitlines():
        line = _clean(raw)
        if not line or not line.strip("-*_="):  # blank, or a divider between questions
            continue

        answer = _ANSWER_RE.match(line)
        if answer:
            finished, explaining = None, False
            if prompt and all(l in options for l in LETTERS):
                finished = ParsedQuestion(
                    prompt=prompt,
                    options=[options[l] for l in LETTERS],
                    correct_option=LETTERS.index(answer.group(1).upper()),
                )
                questions.append(finished)
            prompt, options = None, {}
            continue

        explanation = _EXPLANATION_RE.match(line)
        if explanation and prompt is None:
            explaining = finished is not None
            if finished:
                finished.explanation = explanation.group(1).strip() or None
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
            finished, explaining = None, False
            continue

        # Continuation of a prompt or an explanation that wrapped onto the next line.
        if prompt is not None and not options:
            prompt = f"{prompt} {line}".strip()
        elif explaining and finished:
            finished.explanation = f"{finished.explanation or ''} {line}".strip()

    return questions
