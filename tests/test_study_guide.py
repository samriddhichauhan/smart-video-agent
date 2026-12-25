"""Study guide generation, flashcard scheduling and exports (no network, no API)."""

import io
import json
from datetime import datetime, timedelta, timezone

import pytest
from docx import Document
from langchain_core.messages import AIMessage
from pypdf import PdfReader

from core import study_guide
from core.exceptions import LLMError, ProcessingLimitError
from core.exporter import ExportError, _markup, block, markdown_blocks, render
from core.revision import INTERVALS, MAX_BOX, schedule
from core.transcriber import Segment

SEGMENTS = [Segment(i * 10 + 0.5, i * 10 + 10, f"line {i}") for i in range(7)]  # 0.5 … 60.5
GUIDE = {
    "chapters": [{"title": "End", "start": 41, "summary": "Later."}, {"title": "Start", "start": 0, "summary": "First."}],
    "takeaways": ["Remember this."],
    "notes": [{"heading": "Topic", "points": ["A **bold** point."]}],
    "definitions": [], "formulas": [{"name": "Energy", "formula": "$E = mc²$"}],
    "flashcards": [{"front": "Q?", "back": "A"}, {"front": "q?", "back": "duplicate"}],
}
STARTS = study_guide.timed_text(SEGMENTS, "")[1]


def reply(**changes):
    return json.dumps(GUIDE | changes)


def test_timed_text_marks_real_moments():
    text, starts = study_guide.timed_text(SEGMENTS, "")
    assert starts == [0.5, 20.5, 40.5, 60.5]
    assert text.splitlines()[0] == "[0] line 0 line 1"
    assert study_guide.timed_text([], "plain") == ("plain", [])


def test_parse_orders_cleans_and_snaps():
    guide = study_guide.parse_study_guide(f"```json\n{reply()}\n```", STARTS)
    assert [(c["title"], c["start_seconds"]) for c in guide.chapters] == [("Start", 0.5), ("End", 40.5)]
    assert guide.notes[0]["points"] == ["A bold point."]
    assert guide.formulas == [{"name": "Energy", "formula": "E = mc²", "explanation": ""}]
    assert guide.flashcards == [{"front": "Q?", "back": "A"}]


@pytest.mark.parametrize("start,expected", [("0:41", 40.5), ("[20]", 20.5), (99999, 60.5), ("20s", 20.5)])
def test_chapter_times_always_exist_in_the_transcript(start, expected):
    chapters = [{"title": "T", "start": start, "summary": "S"}]
    assert study_guide.parse_study_guide(reply(chapters=chapters), STARTS).chapters[0]["start_seconds"] == expected


def test_unusable_items_are_dropped():
    good = {"title": "T", "start": 0, "summary": "S"}
    chapters = [None, "text", {"title": "No summary", "start": 0}, {**good, "start": None}, {**good, "start": -5},
                {**good, "start": True}, good]
    guide = study_guide.parse_study_guide(reply(chapters=chapters, definitions="oops", takeaways=[1, None, {}, "x"]), STARTS)
    assert len(guide.chapters) == 1 and guide.definitions == [] and guide.takeaways == ["1", "x"]
    untimed = study_guide.parse_study_guide(reply(), [])
    assert [c["start_seconds"] for c in untimed.chapters] == [None, None]


@pytest.mark.parametrize("raw", ["", "Sorry, I can't.", '{"chapters": [', "[1]", reply(flashcards=[]), reply(chapters=[])])
def test_incomplete_replies_are_rejected(raw):
    with pytest.raises(ValueError):
        study_guide.parse_study_guide(raw, STARTS)


@pytest.fixture
def model(monkeypatch):
    class Model:
        replies, prompts = [], []

        def bind(self, **options):
            assert options == {"response_format": {"type": "json_object"}}
            return self

        def invoke(self, prompt):
            self.prompts.append(prompt)
            item = self.replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return AIMessage(item)

    fake = Model()
    fake.replies, fake.prompts = [], []
    monkeypatch.setattr(study_guide, "get_llm", lambda **_: fake)
    return fake


def test_generate_uses_one_call_and_retries_once(model):
    model.replies = [reply()]
    assert study_guide.generate_study_guide(SEGMENTS, "text {braces}").takeaways == ["Remember this."]
    assert len(model.prompts) == 1 and "[20] line 2" in model.prompts[0]
    model.replies = ["{broken", reply()]
    assert study_guide.generate_study_guide(SEGMENTS, "text").takeaways
    model.replies = ["{broken", "{broken", reply()]
    with pytest.raises(LLMError, match="incomplete"):
        study_guide.generate_study_guide(SEGMENTS, "text")


def test_generate_validates_input_and_wraps_errors(model, set_env):
    with pytest.raises(LLMError):
        study_guide.generate_study_guide([], "  ")
    model.replies = [RuntimeError("boom")]
    with pytest.raises(LLMError, match="study notes failed"):
        study_guide.generate_study_guide([], "text")
    set_env(MAX_LLM_INPUT_CHARS="3")
    with pytest.raises(ProcessingLimitError):
        study_guide.generate_study_guide([], "text")


# ---------------------------------------------------------------- revision

NOW = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)


def test_known_cards_wait_longer_and_forgotten_ones_start_over():
    box, due = 0, NOW
    waits = []
    for _ in range(6):
        now = due
        box, due = schedule(box, due, "good", now)
        waits.append(due - now)
    assert waits == [*INTERVALS[1:], INTERVALS[-1]] and box == MAX_BOX
    assert schedule(4, NOW, "again", NOW) == (0, NOW + timedelta(minutes=10))
    assert schedule(0, NOW, "easy", NOW)[0] == 2
    with pytest.raises(ValueError):
        schedule(0, NOW, "perfect", NOW)


def test_practising_early_only_counts_for_cards_being_learned():
    later = NOW + timedelta(days=2)
    assert schedule(2, later, "easy", NOW) == (2, later)
    assert schedule(2, later, "again", NOW)[0] == 0
    assert schedule(0, NOW + timedelta(minutes=5), "good", NOW)[0] == 1


# ---------------------------------------------------------------- export

SUMMARY = "# Big\n\nSome **bold** and *slanted* <b>text</b>.\n\n1. one\n2. two\n   - inner\n\n| a | b |\n|---|---|\n| 1 | 2 |"


def test_markdown_blocks():
    blocks = markdown_blocks(SUMMARY)
    assert [(b.kind, b.level, b.number) for b in blocks] == [
        ("h2", 0, 0), ("text", 0, 0), ("number", 0, 1), ("number", 0, 2), ("bullet", 1, 0), ("text", 0, 0), ("text", 0, 0)]
    assert [r.text for r in blocks[1].runs if r.bold] == ["bold"]
    assert "<b>" in "".join(r.text for r in blocks[1].runs)
    assert "".join(r.text for r in blocks[-1].runs) == "1  |  2"


BLOCKS = (block("title", "प्रकाश & <light>"), block("meta", "x"), *markdown_blocks(SUMMARY),
          block("text", "विद्यार्थी E = mc² ≤ √x 😀\x00"))


def test_pdf_and_docx_contain_the_text():
    pdf = PdfReader(io.BytesIO(render("pdf", "T", BLOCKS)))
    text = "".join(p.extract_text() for p in pdf.pages)
    assert "<light>" in text and "E = mc² ≤ √x" in text and "<b>text</b>" in text
    assert pdf.metadata.title == "T"
    document = Document(io.BytesIO(render("docx", "T", BLOCKS)))
    paragraphs = [p.text for p in document.paragraphs]
    assert paragraphs[0] == "प्रकाश & <light>" and "2.\ttwo" in paragraphs and paragraphs[-1].startswith("विद्यार्थी")


def test_hindi_words_never_change_font_midway():
    """ReportLab garbles a word that switches font while its letters are being joined."""
    markup = lambda text: _markup(markdown_blocks(text)[0], heading=False)
    assert markup("**प्रकाश**: light") == '<font name="Hindi-Bold">प्रकाश:</font> <font name="Body">light</font>'
    assert markup("रंग(colour)") == '<font name="Hindi">रंग</font> <font name="Body">(colour)</font>'
    assert markup("**a**b") == '<font name="Body-Bold">a</font><font name="Body">b</font>'


def test_render_is_cached_by_content():
    render.cache_clear()
    assert render("docx", "T", BLOCKS) is render("docx", "T", BLOCKS)
    render("docx", "Other", BLOCKS)
    assert (render.cache_info().hits, render.cache_info().misses) == (1, 2)


def test_pdf_refuses_scripts_it_cannot_draw():
    blocks = (block("text", "これは日本語です"),)
    with pytest.raises(ExportError, match="Word"):
        render("pdf", "T", blocks)
    assert render("docx", "T", blocks)
