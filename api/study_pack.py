"""Lays out a video's study material for PDF and Word export."""

from __future__ import annotations

from core.exporter import Block, block, markdown_blocks, run
from db.models import Quiz, StudyGuide, Summary, Video

LETTERS = "ABCDEFGHIJ"


def timecode(seconds: float) -> str:
    minutes, s = divmod(int(seconds), 60)
    hours, m = divmod(minutes, 60)
    return f"{hours}:{m:02}:{s:02}" if hours else f"{m}:{s:02}"


def build_blocks(video: Video, summary: Summary | None, guide: StudyGuide | None, quiz: Quiz | None) -> tuple[Block, ...]:
    source = " · ".join(part for part in (video.channel, video.url) if part)
    blocks = [block("title", video.title or "Untitled video"), block("meta", source)]

    if summary:
        blocks += [block("h1", "Summary"), *markdown_blocks(summary.content)]
    if guide:
        blocks += [block("h1", "Key takeaways"), *(block("bullet", t) for t in guide.takeaways)]
        blocks.append(block("h1", "Chapters"))
        for chapter in guide.chapters:
            start = chapter["start_seconds"]
            blocks += [block("h2", chapter["title"] if start is None else f"{timecode(start)} {chapter['title']}"),
                       block("text", chapter["summary"])]
        blocks.append(block("h1", "Study notes"))
        for section in guide.notes:
            blocks += [block("h2", section["heading"]), *(block("bullet", p) for p in section["points"])]
        if guide.definitions:
            blocks += [block("h1", "Definitions"),
                       *(block("text", d["term"], run(f": {d['definition']}"), bold=True) for d in guide.definitions)]
        if guide.formulas:
            blocks.append(block("h1", "Formulas"))
            for f in guide.formulas:
                blocks += [block("h2", f["name"]), block("text", f["formula"], bold=True)]
                if f["explanation"]:
                    blocks.append(block("text", f["explanation"]))
        if guide.flashcards:
            blocks.append(block("h1", "Flashcards"))
            for i, card in enumerate(guide.flashcards, start=1):
                blocks += [block("number", card.front, number=i, bold=True), Block("text", (run(card.back),), level=1)]
    if quiz and quiz.questions:
        level = f" ({quiz.difficulty.value})" if quiz.difficulty else ""
        blocks.append(block("h1", f"Quiz{level}"))
        for i, q in enumerate(quiz.questions, start=1):
            blocks.append(block("number", q.prompt, number=i, bold=True))
            blocks += [Block("text", (run(f"{LETTERS[j]}) {option}"),), level=1) for j, option in enumerate(q.options)]
        blocks.append(block("h1", "Quiz answers"))
        for i, q in enumerate(quiz.questions, start=1):
            answer = f"{LETTERS[q.correct_option]}) {q.options[q.correct_option]}"
            blocks.append(block("number", answer, *([run(f". {q.explanation}")] if q.explanation else []),
                                number=i, bold=True))
    return tuple(blocks)
