"""PDF and Word versions of a study pack.

``markdown_blocks`` and the API build a list of simple blocks; ``render`` turns the same
blocks into either format. PDFs use fonts shipped in ``core/fonts`` so they look the same on
every machine: DejaVu Sans (Latin, Greek, Cyrillic, maths) and Noto Sans Devanagari (Hindi).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import RLock
from xml.sax.saxutils import escape

from core.exceptions import VideoAssistantError

FONTS = Path(__file__).parent / "fonts"
# XML (and so .docx) can't hold these characters at all.
_FORBIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


class ExportError(VideoAssistantError):
    """The content can't be written in the requested format."""


@dataclass(frozen=True)
class Run:
    text: str
    bold: bool = False
    italic: bool = False


@dataclass(frozen=True)
class Block:
    """``kind``: title, meta, h1, h2, h3, text, bullet or number."""

    kind: str
    runs: tuple[Run, ...]
    level: int = 0   # nesting of list items
    number: int = 0  # for "number"


def block(kind: str, text: str, *more: Run, bold: bool = False, number: int = 0) -> Block:
    return Block(kind, (Run(_FORBIDDEN.sub("", text), bold), *more), number=number)


def run(text: str, bold: bool = False) -> Run:
    return Run(_FORBIDDEN.sub("", text), bold)


# ---------------------------------------------------------------- Markdown (AI summaries)

def _inline_runs(token) -> tuple[Run, ...]:
    runs: list[Run] = []
    bold = italic = 0
    for child in token.children or []:
        if child.type in ("strong_open", "strong_close"):
            bold += child.nesting
        elif child.type in ("em_open", "em_close"):
            italic += child.nesting
        elif child.type in ("softbreak", "hardbreak"):
            runs.append(Run(" "))
        elif child.content:  # text, code, and raw HTML, which is shown as plain text
            runs.append(Run(child.content, bold > 0, italic > 0))
    return tuple(runs)


def markdown_blocks(text: str) -> list[Block]:
    from markdown_it import MarkdownIt

    blocks: list[Block] = []
    lists: list[int | None] = []  # next number for ordered lists, None for bullets
    kind, marker_used = "text", True
    row: list[Run] | None = None
    for token in MarkdownIt("commonmark").enable("table").parse(_FORBIDDEN.sub("", text)):
        if token.type == "heading_open":
            kind = "h2" if token.tag in ("h1", "h2") else "h3"
        elif token.type == "heading_close":
            kind = "text"
        elif token.type == "ordered_list_open":
            lists.append(int(token.attrGet("start") or 1))
        elif token.type == "bullet_list_open":
            lists.append(None)
        elif token.type in ("ordered_list_close", "bullet_list_close"):
            lists.pop()
        elif token.type == "list_item_open":
            marker_used = False
        elif token.type == "tr_open":
            row = []
        elif token.type == "tr_close":
            blocks.append(Block("text", tuple(row or ())))
            row = None
        elif token.type in ("fence", "code_block", "html_block"):
            blocks += [Block("text", (Run(line),)) for line in token.content.splitlines() if line.strip()]
        elif token.type == "inline":
            runs = _inline_runs(token)
            if row is not None:
                row += [*([Run("  |  ")] if row else []), *runs]
            elif lists and not marker_used:
                marker_used = True
                number = lists[-1]
                if number is not None:
                    lists[-1] = number + 1
                blocks.append(Block("bullet" if number is None else "number", runs, len(lists) - 1, number or 0))
            else:
                blocks.append(Block(kind, runs, len(lists)))
    return [b for b in blocks if any(r.text.strip() for r in b.runs)]


# ---------------------------------------------------------------- PDF

_DEVANAGARI = r"\u0900-\u097f\u1cd0-\u1cff\ua8e0-\ua8ff\u200c\u200d"
_HINDI = re.compile(f"[{_DEVANAGARI}]+")
_pdf_lock = RLock()  # reportlab's fonts are global state, so write one PDF at a time


@lru_cache(maxsize=1)
def _load_fonts() -> tuple[frozenset[int], frozenset[int]]:
    """Register the fonts and return the characters each family can draw."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for name, regular, bold in (("Body", "DejaVuSans", "DejaVuSans-Bold"),
                                ("Hindi", "NotoSansDevanagari-Regular", "NotoSansDevanagari-Bold")):
        pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{regular}.ttf"), shapable=True))
        pdfmetrics.registerFont(TTFont(f"{name}-Bold", str(FONTS / f"{bold}.ttf"), shapable=True))
    return tuple(frozenset(pdfmetrics.getFont(n).face.charToGlyph) for n in ("Body", "Hindi"))


def _fonts() -> tuple[frozenset[int], frozenset[int]]:
    with _pdf_lock:
        return _load_fonts()


def _check_script(blocks: tuple[Block, ...]) -> None:
    """Refuse to write a PDF full of empty boxes. A few emoji are simply left out."""
    drawable = frozenset.union(*_fonts())
    letters = [c for b in blocks for r in b.runs for c in r.text if c.isalpha()]
    unknown = sum(ord(c) not in drawable for c in letters)
    if unknown > 0.02 * len(letters):
        raise ExportError("PDF export doesn’t support this language yet. Export as Word instead.")


def _is_hindi(b: Block) -> bool:
    return any(_HINDI.search(r.text) for r in b.runs)


def _tag(text: str, font: str, known: frozenset[int]) -> str:
    drawn = "".join(c for c in text if c.isspace() or ord(c) in known)
    return f'<font name="{font}">{escape(drawn)}</font>' if drawn else ""


def _markup(b: Block, heading: bool) -> str:
    body, hindi = _fonts()
    if not _is_hindi(b):
        return "".join(_tag(r.text, "Body-Bold" if r.bold or heading else "Body", body) for r in b.runs)

    # Hindi letters are joined ("shaped") a whole word at a time in one font, and changing
    # font inside a word garbles it. So every word gets exactly one font.
    letters = [(c, r.bold or heading) for r in b.runs for c in r.text]
    text, words = "".join(c for c, _ in letters), []
    for match in re.finditer(r"\S+", text):
        word, bold = match.group(), "-Bold" if letters[match.start()][1] else ""
        if not _HINDI.search(word):
            pieces = [(word, "Body", body)]
        elif all(ord(c) in hindi for c in word):  # it also has digits and punctuation
            pieces = [(word, "Hindi", hindi)]
        else:  # e.g. Hindi with an English word in brackets: set them apart
            pieces = [(p, "Hindi", hindi) if _HINDI.match(p) else (p, "Body", body)
                      for p in re.split(f"([{_DEVANAGARI}]+)", word) if p]
        words += [_tag(piece, font + bold, known) for piece, font, known in pieces]
    return " ".join(w for w in words if w)


def _pdf(title: str, blocks: tuple[Block, ...]) -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    _check_script(blocks)

    def style(name, size, before, after, color="#1a2420", **extra):
        return ParagraphStyle(name, fontName="Body", fontSize=size, leading=size * 1.5, spaceBefore=before,
                              spaceAfter=after, textColor=HexColor(color), **extra)

    styles = {
        "title": style("title", 20, 0, 4), "meta": style("meta", 9, 0, 6, "#5c6762"),
        "h1": style("h1", 15, 18, 6, keepWithNext=1), "h2": style("h2", 11.5, 10, 3, keepWithNext=1),
        "h3": style("h3", 10, 8, 2, keepWithNext=1), "text": style("text", 10, 0, 5),
    }

    def paragraph(b: Block) -> Paragraph:
        heading = b.kind in ("title", "h1", "h2", "h3")
        base = styles.get(b.kind, styles["text"])
        listed = b.kind in ("bullet", "number")
        indent = 16 * (b.level + listed)
        if indent:
            base = ParagraphStyle(f"{base.name}-{indent}", parent=base, leftIndent=indent, spaceAfter=3,
                                  bulletFontName="Body", bulletFontSize=10, bulletIndent=indent - 14)
        if _is_hindi(b):
            # Only Hindi needs shaping. In Latin text it would join letters like "st" into one
            # character, which breaks searching and copying.
            base = ParagraphStyle(f"{base.name}-shaped", parent=base, shaping=1)
        marker = {"bullet": "•", "number": f"{b.number}."}.get(b.kind)
        return Paragraph(_markup(b, heading), base, bulletText=marker)

    def footer(canvas, doc):
        canvas.setFont("Body", 8)
        canvas.setFillColor(HexColor("#5c6762"))
        canvas.drawCentredString(A4[0] / 2, 10 * mm, str(doc.page))

    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, title=title, author="AI Video Assistant", leftMargin=20 * mm,
                      rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=20 * mm,
                      ).build([paragraph(b) for b in blocks], onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


# ---------------------------------------------------------------- Word

def _docx(title: str, blocks: tuple[Block, ...]) -> bytes:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Pt

    document = Document()
    document.core_properties.title = title[:255]
    document.core_properties.author = "AI Video Assistant"
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:cs"), "Nirmala UI")  # Hindi

    named = {"title": "Title", "h1": "Heading 1", "h2": "Heading 2", "h3": "Heading 3"}
    for b in blocks:
        paragraph = document.add_paragraph(style="List Bullet" if b.kind == "bullet" else named.get(b.kind))
        if b.kind in ("bullet", "number") or b.level:
            paragraph.paragraph_format.left_indent = Pt(18 * (b.level + (b.kind != "text")))
        if b.kind == "number":
            # Typed numbers: Word's own numbering would run on from one list to the next.
            paragraph.paragraph_format.first_line_indent = Pt(-18)
            paragraph.paragraph_format.tab_stops.add_tab_stop(Pt(18 * (b.level + 1)))
            paragraph.add_run(f"{b.number}.\t")
        for r in b.runs:
            added = paragraph.add_run(r.text)
            added.bold, added.italic = r.bold or None, r.italic or None
            if b.kind == "meta":
                added.font.size = Pt(9)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


@lru_cache(maxsize=32)
def render(fmt: str, title: str, blocks: tuple[Block, ...]) -> bytes:
    """The finished file. Cached by its exact content, so a repeat download is instant and never stale."""
    if fmt == "docx":
        return _docx(title, blocks)
    with _pdf_lock:
        return _pdf(title, blocks)
