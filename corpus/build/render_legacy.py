"""Renders the IT guide as if exported from an old wiki: hard line breaks, hyphenation, own running head."""
from pathlib import Path

import pyphen
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from legacy_layout import layout_paragraph

PRODUCER = "WikiPro 4.2 PDF Export"
PAGE_W, PAGE_H = A4
MARGIN = 25 * mm
BODY_W = PAGE_W - 2 * MARGIN
FONT, BOLD = "Helvetica", "Helvetica-Bold"
SIZE, LEADING = 10, 13.5


def measure(text: str) -> float:
    return stringWidth(text, FONT, SIZE)


def parse_blocks(source: str) -> list[tuple[str, str]]:
    blocks = []
    for raw in source.strip().split("\n\n"):
        text = " ".join(line.strip() for line in raw.strip().splitlines())
        if not text:
            continue
        if text.startswith("## "):
            blocks.append(("heading", text[3:]))
        elif text.startswith("# "):
            blocks.append(("title", text[2:]))
        else:
            blocks.append(("para", text))
    return blocks


def render_legacy_pdf(source: str, out_path: Path, *, running_head: str, title: str, hyphenate: bool = True) -> Path:
    dic = pyphen.Pyphen(lang="de_DE")

    def hyphenate_word(word: str) -> list[tuple[str, str]]:
        if not hyphenate:
            return []
        return [(a, b) for a, b in dic.iterate(word) if b[:1].islower()]

    c = canvas.Canvas(str(out_path), pagesize=A4, invariant=1)
    c.setTitle(title)
    c.setAuthor("Interne IT")
    c.setCreator("WikiPro 4.2")
    c.setProducer(PRODUCER)

    page = 1
    y = 0.0

    def start_page() -> None:
        nonlocal y
        c.setFont(FONT, 8)
        c.drawString(MARGIN, PAGE_H - 15 * mm, running_head)
        c.drawCentredString(PAGE_W / 2, 12 * mm, f"- {page} -")
        y = PAGE_H - MARGIN

    def need(height: float) -> None:
        nonlocal page
        if y - height < MARGIN:
            c.showPage()
            page += 1
            start_page()

    def draw_line(text: str, font: str, size: float, leading: float, justify: bool = False) -> None:
        nonlocal y
        need(leading)
        y -= leading
        t = c.beginText(MARGIN, y)
        t.setFont(font, size)
        gaps = text.count(" ")
        t.setWordSpace((BODY_W - stringWidth(text, font, size)) / gaps if justify and gaps else 0)
        t.textOut(text)
        c.drawText(t)

    start_page()
    for kind, text in parse_blocks(source):
        if kind == "title":
            draw_line(text, BOLD, 16, 22)
            y -= 6
        elif kind == "heading":
            need(3 * LEADING)
            y -= 8
            draw_line(text, BOLD, 12, 16)
            y -= 2
        else:
            for line, justify in layout_paragraph(text, BODY_W, measure, hyphenate_word):
                draw_line(line, FONT, SIZE, LEADING, justify)
            y -= 6
    c.save()
    return out_path
