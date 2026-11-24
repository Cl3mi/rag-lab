# Document Corpus Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generate the 5 German corpus files for MCIT Consulting GmbH (4 PDFs + 1 xlsx) plus the golden set, and prove with automated checks that every planned RAG problem really occurs.

**Architecture:** Everything lives in `corpus/`. A Docker image (`rag-lab-corpus`) holds Python + WeasyPrint + reportlab + openpyxl. `build.py` renders the sources into `corpus/out/`. `corpus/build.sh` then extracts each PDF the way the lab will: with n8n's own PDF library (inside the running n8n container) and with Docling Serve (OCR off). `verify.py` checks the extractions, and only on success are the files copied into `lab/docs/` (committed).

**Tech Stack:** Python 3.12, WeasyPrint 70.0, reportlab 5.1.1, pyphen 0.18.1, openpyxl 3.1.5, Jinja2 3.1.6, Markdown 3.11.3, PyYAML 6.0.4, pypdf 7.1.1 (tests only), pytest 8.4.2; Node (inside the n8n image) for the simple extraction; Docling Serve `/v1/convert/file`.

**Spec:** `docs/superpowers/specs/2026-11-24-document-corpus-design.md`. Facts in its §3.1 are binding. Don't change them without changing the spec.

**Verified facts this plan relies on (checked live on the dev stack, n8n 2.48.8):**
- n8n's "Extract from File" (PDF) uses `pdfjs-dist@6.3.289` and this joining logic (`n8n-nodes-base/dist/utils/binary.js`, `parseText`): items with the same `transform[5]` (baseline) are joined with `''`, and a new baseline is prefixed with `\n`. Pages are joined with `\n\n`.
- pdfjs resolves inside the n8n container via `createRequire(realpathSync("/usr/local/lib/node_modules/n8n/node_modules/n8n-nodes-base") + "/package.json")`, then `resolve("pdfjs-dist/legacy/build/pdf.mjs")` and `resolve("@thednp/dommatrix")`. The bare path (without `realpathSync`) fails because of the pnpm layout.
- Docling: `curl -X POST localhost:5001/v1/convert/file -F "files=@-;filename=x.pdf" -F to_formats=md -F do_ocr=false`, run inside the docling container, returns JSON with `status` and `document.md_content`.

**Conventions:** Match the existing repo. Python files are small and focused, the tests are pytest, and bash scripts source `scripts/lib.sh` (which provides `section/pass/fail/die`, `compose`, `docling_healthy`, `require_env`). Commit after every task.

---

## File map

| File | Responsibility |
|---|---|
| `corpus/build/Dockerfile`, `requirements.txt`, `pytest.ini` | Build/test image `rag-lab-corpus` |
| `corpus/build/format_fix.py` | Reference format fix (twin of the later n8n Code node) |
| `corpus/build/legacy_layout.py` | Line breaking with hyphenation for the "old system" PDF (pure, testable) |
| `corpus/build/render_legacy.py` | reportlab renderer for #4 |
| `corpus/build/render_weasy.py` | Markdown → HTML → PDF for #1–#3 |
| `corpus/build/render_workbook.py` | openpyxl renderer for #5 |
| `corpus/build/build.py` | Renders all 5 files (CLI: `python build.py SRC OUT`) |
| `corpus/build/verify.py` | All checks from spec §6 (CLI: `python verify.py OUT GOLDEN UEBER_UNS`) |
| `corpus/build/extract-simple.mjs` | Runs inside the n8n container: PDF on stdin → `{pages, producer}` JSON |
| `corpus/build/tests/…` | pytest |
| `corpus/style/mcit.css` | Page layout, header/footer, tables for WeasyPrint |
| `corpus/src/*` | Content sources |
| `corpus/golden-set.yaml` | Golden set |
| `corpus/build.sh` | build → extract → verify → copy into `lab/docs/` |
| `run-tests.sh`, `.gitignore`, `README.md` | Wiring |

---

### Task 1: Scaffold the corpus image and test wiring

**Files:**
- Create: `corpus/build/Dockerfile`, `corpus/build/requirements.txt`, `corpus/build/pytest.ini`, `corpus/build/tests/__init__.py`, `corpus/build/tests/test_environment.py`
- Modify: `.gitignore`, `run-tests.sh`

- [ ] **Step 1: Write the environment smoke test**

`corpus/build/tests/test_environment.py`:
```python
def test_weasyprint_renders_a_pdf():
    from weasyprint import HTML

    pdf = HTML(string="<p>Grüß Gott</p>").write_pdf()
    assert pdf.startswith(b"%PDF")


def test_libraries_import():
    import jinja2, markdown, openpyxl, pyphen, pypdf, reportlab, yaml  # noqa: F401

    assert pyphen.Pyphen(lang="de_DE")
```

- [ ] **Step 2: Create the image files**

`corpus/build/requirements.txt`:
```
weasyprint==70.0
reportlab==5.1.1
pyphen==0.18.1
openpyxl==3.1.5
Jinja2==3.1.6
Markdown==3.11.3
PyYAML==6.0.4
pypdf==7.1.1
pytest==8.4.2
```

`corpus/build/Dockerfile`:
```dockerfile
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
# The corpus folder is mounted at /corpus and the container runs as the calling user.
ENV HOME=/tmp PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /corpus/build
```

`corpus/build/pytest.ini`:
```ini
[pytest]
testpaths = tests
pythonpath = .
addopts = -p no:cacheprovider
```

`corpus/build/tests/__init__.py`: empty file.

- [ ] **Step 3: Wire into `.gitignore` and `run-tests.sh`**

Append to `.gitignore`:
```
corpus/out/
```

In `run-tests.sh`, insert before `echo "== shell syntax =="`:
```bash
echo "== corpus =="
docker build -q -t rag-lab-corpus corpus/build >/dev/null
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q
```
Also change the shell-syntax loop to include the new script: `for f in ./*.sh scripts/*.sh corpus/*.sh; do` (and the same globs in the `shellcheck -x` line). `corpus/build.sh` is created in Task 10. Until then the glob matches nothing, and bash leaves the literal `corpus/*.sh`. So add `shopt -s nullglob` near the top of `run-tests.sh` (after `set -euo pipefail`).

- [ ] **Step 4: Build and run the tests**

Run: `docker build -q -t rag-lab-corpus corpus/build && docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q`
Expected: `2 passed`. If a pinned version fails to install, use the newest release of the same major version, and note the change in the commit message.

- [ ] **Step 5: Commit**

```bash
git add corpus/build .gitignore run-tests.sh
git commit -m "feat(corpus): build image and test wiring"
```

---

### Task 2: Reference format fix

**Files:**
- Create: `corpus/build/format_fix.py`
- Test: `corpus/build/tests/test_format_fix.py`

- [ ] **Step 1: Write the failing tests**

```python
from format_fix import fix_format


def test_rejoins_hyphenated_words():
    assert fix_format("Pass-\nwörter müssen") == "Passwörter müssen"


def test_keeps_real_compound_hyphens():
    assert fix_format("die ERP-\nund CRM-Systeme") == "die ERP- und CRM-Systeme"
    assert fix_format("per E-\nMail") == "per E- Mail"


def test_joins_lines_inside_a_paragraph():
    assert fix_format("erste Zeile\nzweite Zeile") == "erste Zeile zweite Zeile"


def test_keeps_paragraph_breaks():
    assert fix_format("Absatz eins.\n\nAbsatz zwei.") == "Absatz eins.\n\nAbsatz zwei."


def test_handles_spaces_around_line_breaks():
    assert fix_format("Bereitschafts- \n  hotline") == "Bereitschaftshotline"
```

- [ ] **Step 2: Run them to see them fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_format_fix.py`
Expected: FAIL, `ModuleNotFoundError: No module named 'format_fix'`

- [ ] **Step 3: Implement**

`corpus/build/format_fix.py`:
```python
"""Reference format fix for PDFs with hard line breaks and syllable hyphenation.

The n8n Code node in the lab does exactly this; keep the two in sync.
"""
import re

_HYPHENATED = re.compile(r"([a-zäöüß])-[ \t]*\n[ \t]*([a-zäöüß])")
_SINGLE_BREAK = re.compile(r"[ \t]*(?<!\n)\n(?!\n)[ \t]*")


def fix_format(text: str) -> str:
    """Rejoin words split at a line end, then turn single line breaks into spaces."""
    text = _HYPHENATED.sub(r"\1\2", text)
    return _SINGLE_BREAK.sub(" ", text)
```

- [ ] **Step 4: Run the tests to see them pass**

Run: the same command as Step 2. Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add corpus/build/format_fix.py corpus/build/tests/test_format_fix.py
git commit -m "feat(corpus): reference format fix"
```

---

### Task 3: Line layout with hyphenation (for the "old system" PDF)

**Files:**
- Create: `corpus/build/legacy_layout.py`
- Test: `corpus/build/tests/test_legacy_layout.py`

Rules:
- Greedy filling.
- A word containing `~` is **forced** to split there, at the end of a line: `prefix-` ends the line and the rest starts the next. If `prefix-` doesn't fit on the current line, the current line ends first.
- A word that doesn't fit is hyphenated at the longest pyphen split that fits, but only where the rest starts with a lowercase letter.
- Words that already contain `-` are never split.
- Each output line is `(text, justify)`. The last line of a paragraph is not justified, and neither is a forced-break line that is less than 75 % full.

- [ ] **Step 1: Write the failing tests** (`measure=len` makes widths predictable)

```python
from legacy_layout import layout_paragraph


def no_hyphenation(word):
    return []


def test_greedy_fill_and_last_line_not_justified():
    lines = layout_paragraph("aa bb cc dd", 5, len, no_hyphenation)
    assert lines == [("aa bb", True), ("cc dd", False)]


def test_forced_split_ends_the_line():
    lines = layout_paragraph("xx Pass~wörter yy", 20, len, no_hyphenation)
    assert lines[0][0] == "xx Pass-"
    assert lines[1][0].startswith("wörter")


def test_forced_split_moves_to_next_line_when_prefix_does_not_fit():
    lines = layout_paragraph("aaaa Pass~wörter", 6, len, no_hyphenation)
    assert [t for t, _ in lines] == ["aaaa", "Pass-", "wörter"]


def test_short_forced_line_is_not_justified():
    lines = layout_paragraph("Pass~wörter und mehr", 20, len, no_hyphenation)
    assert lines[0] == ("Pass-", False)


def test_hyphenates_long_word_at_longest_fitting_split():
    def hyph(word):
        return [("Sicher", "heits"), ("Si", "cherheits")] if word == "Sicherheits" else []

    lines = layout_paragraph("ab Sicherheits", 10, len, hyph)
    assert lines[0][0] == "ab Sicher-"
    assert lines[1][0] == "heits"


def test_never_splits_words_with_hyphen():
    def hyph(word):
        return [("Fir", "men-Laptop")]

    lines = layout_paragraph("ab Firmen-Laptop", 8, len, hyph)
    assert [t for t, _ in lines] == ["ab", "Firmen-Laptop"]


def test_overlong_word_on_empty_line_is_kept():
    lines = layout_paragraph("Donaudampfschiff", 5, len, no_hyphenation)
    assert lines == [("Donaudampfschiff", False)]
```

- [ ] **Step 2: Run them to see them fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_legacy_layout.py`
Expected: FAIL, `No module named 'legacy_layout'`

- [ ] **Step 3: Implement**

`corpus/build/legacy_layout.py`:
```python
"""Line breaking for the 'exported from an old system' PDF: greedy, with syllable hyphenation."""
from typing import Callable

Measure = Callable[[str], float]
Hyphenate = Callable[[str], list[tuple[str, str]]]  # longest split first

FORCED = "~"
MIN_FILL_TO_JUSTIFY = 0.75


def layout_paragraph(text: str, max_width: float, measure: Measure, hyphenate: Hyphenate) -> list[tuple[str, bool]]:
    lines: list[tuple[str, bool]] = []
    current: list[str] = []

    def width(words: list[str]) -> float:
        return measure(" ".join(words))

    def flush(justify: bool) -> None:
        nonlocal current
        if current:
            lines.append((" ".join(current), justify))
        current = []

    for word in text.split():
        if FORCED in word:
            prefix, rest = word.split(FORCED, 1)
            if current and width(current + [prefix + "-"]) > max_width:
                flush(True)
            current.append(prefix + "-")
            flush(width(current) >= MIN_FILL_TO_JUSTIFY * max_width)
            current = [rest.replace(FORCED, "")]
            continue
        if not current or width(current + [word]) <= max_width:
            current.append(word)
            continue
        if "-" not in word:
            for prefix, rest in hyphenate(word):
                if width(current + [prefix + "-"]) <= max_width:
                    current.append(prefix + "-")
                    flush(True)
                    current = [rest]
                    break
            else:
                flush(True)
                current = [word]
        else:
            flush(True)
            current = [word]
    flush(False)
    return lines
```

- [ ] **Step 4: Run the tests to see them pass**

Run: the same command as Step 2. Expected: `7 passed`

- [ ] **Step 5: Commit**

```bash
git add corpus/build/legacy_layout.py corpus/build/tests/test_legacy_layout.py
git commit -m "feat(corpus): line layout with hyphenation for the legacy PDF"
```

---

### Task 4: Legacy PDF renderer (reportlab)

**Files:**
- Create: `corpus/build/render_legacy.py`
- Test: `corpus/build/tests/test_render_legacy.py`

Source format: `# ` is the title, `## ` a heading, and any other non-empty block (separated by blank lines) is a paragraph. A paragraph's lines are joined with spaces before layout.

- [ ] **Step 1: Write the failing tests**

```python
from pypdf import PdfReader

from render_legacy import PRODUCER, render_legacy_pdf

SOURCE = """# Titel

## Abschnitt

""" + " ".join(["Wort"] * 400) + " Pass~wörter " + " ".join(["Satz"] * 400)


def test_renders_pages_with_running_head_page_numbers_and_producer(tmp_path):
    out = render_legacy_pdf(SOURCE, tmp_path / "x.pdf", running_head="Kopfzeile Export", title="Titel")
    reader = PdfReader(out)
    assert len(reader.pages) >= 2
    texts = [p.extract_text() for p in reader.pages]
    assert all("Kopfzeile Export" in t for t in texts)
    assert "- 1 -" in texts[0] and "- 2 -" in texts[1]
    assert reader.metadata.producer == PRODUCER == "WikiPro 4.2 PDF Export"
    assert reader.metadata.title == "Titel"


def test_forced_split_is_visible_in_extracted_text(tmp_path):
    out = render_legacy_pdf(SOURCE, tmp_path / "x.pdf", running_head="K", title="T")
    text = "\n".join(p.extract_text() for p in PdfReader(out).pages)
    assert "Pass-\nwörter" in text


def test_output_is_deterministic(tmp_path):
    a = render_legacy_pdf(SOURCE, tmp_path / "a.pdf", running_head="K", title="T").read_bytes()
    b = render_legacy_pdf(SOURCE, tmp_path / "b.pdf", running_head="K", title="T").read_bytes()
    assert a == b
```

- [ ] **Step 2: Run them to see them fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_render_legacy.py`
Expected: FAIL, `No module named 'render_legacy'`

- [ ] **Step 3: Implement**

`corpus/build/render_legacy.py`:
```python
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


def render_legacy_pdf(source: str, out_path: Path, *, running_head: str, title: str) -> Path:
    dic = pyphen.Pyphen(lang="de_DE")

    def hyphenate(word: str) -> list[tuple[str, str]]:
        return [(a, b) for a, b in dic.iterate(word) if b[:1].islower()]

    def measure(text: str) -> float:
        return stringWidth(text, FONT, SIZE)

    c = canvas.Canvas(str(out_path), pagesize=A4, invariant=1)
    c.setTitle(title)
    c.setAuthor("Interne IT")
    c.setCreator("WikiPro 4.2")
    c._doc.info.producer = PRODUCER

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
        if justify and gaps:
            t.setWordSpace((BODY_W - stringWidth(text, font, size)) / gaps)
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
            for line, justify in layout_paragraph(text, BODY_W, measure, hyphenate):
                draw_line(line, FONT, SIZE, LEADING, justify)
            y -= 6
    c.save()
    return out_path
```

- [ ] **Step 4: Run the tests to see them pass**

Run: the same command as Step 2. Expected: `3 passed`. If `reader.metadata.producer` still shows ReportLab's default, set the producer through the public API instead. Check `help(canvas.Canvas)` for a producer setter in reportlab 5, use it, and keep the test unchanged.

- [ ] **Step 5: Commit**

```bash
git add corpus/build/render_legacy.py corpus/build/tests/test_render_legacy.py
git commit -m "feat(corpus): legacy-style PDF renderer"
```

---

### Task 5: WeasyPrint renderer and company stylesheet

**Files:**
- Create: `corpus/style/mcit.css`, `corpus/build/render_weasy.py`
- Test: `corpus/build/tests/test_render_weasy.py`

- [ ] **Step 1: Write the failing tests**

```python
from pypdf import PdfReader

from render_weasy import render_pdf

DISCLAIMER_START = "Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt."


def test_header_footer_and_page_numbers_on_every_page(tmp_path):
    md = "# Titel\n\n" + "\n\n".join(["Ein Absatz mit etwas Text. " * 20] * 12)
    out = render_pdf(md, tmp_path / "x.pdf", title="Titel", header="MCIT · Test · INTERN", created="2025-01-13T09:00:00+01:00")
    reader = PdfReader(out)
    assert len(reader.pages) >= 2
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text()
        assert "MCIT · Test · INTERN" in text
        assert DISCLAIMER_START in " ".join(text.split())
        assert f"Seite {i} von {len(reader.pages)}" in text
    assert reader.metadata.title == "Titel"


def test_html_tables_with_lists_render(tmp_path):
    md = "<table><tr><td>Nebenkosten</td><td><ul><li>Parkgebühren</li><li>WLAN im Hotel</li></ul></td></tr></table>"
    out = render_pdf(md, tmp_path / "t.pdf", title="T", header="H", created="2025-01-13T09:00:00+01:00")
    text = PdfReader(out).pages[0].extract_text()
    assert "Parkgebühren" in text and "WLAN im Hotel" in text
```

- [ ] **Step 2: Run them to see them fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_render_weasy.py`
Expected: FAIL, `No module named 'render_weasy'`

- [ ] **Step 3: Implement the stylesheet**

`corpus/style/mcit.css`:
```css
/* MCIT Consulting GmbH - house style for internal documents (WeasyPrint). */
@page {
  size: A4;
  margin: 30mm 22mm 34mm 22mm;
  @top-center {
    /* content is set per document by render_weasy.py */
    width: 100%;
    vertical-align: bottom;
    padding-bottom: 3mm;
    border-bottom: 0.5pt solid #1f3a5f;
    font: 8pt "DejaVu Sans", sans-serif;
    color: #1f3a5f;
  }
  @bottom-left {
    content: "Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt. Eine Weitergabe an Dritte ist nur mit schriftlicher Zustimmung der Geschäftsführung zulässig.";
    width: 75%;
    vertical-align: top;
    padding-top: 4mm;
    font: 7.5pt "DejaVu Sans", sans-serif;
    color: #555;
  }
  @bottom-right {
    content: "Seite " counter(page) " von " counter(pages);
    vertical-align: top;
    padding-top: 4mm;
    font: 8pt "DejaVu Sans", sans-serif;
    color: #555;
  }
}

html { font: 11pt/1.5 "DejaVu Sans", sans-serif; color: #222; hyphens: none; }
h1 { font-size: 19pt; color: #1f3a5f; margin: 0 0 2mm; }
h2 { font-size: 13pt; color: #1f3a5f; margin: 7mm 0 2mm; }
p { margin: 0 0 3mm; text-align: left; }
ul { margin: 0 0 3mm; padding-left: 6mm; }

table { border-collapse: collapse; width: 100%; margin: 2mm 0 4mm; font-size: 10pt; }
th, td { border: 0.5pt solid #9aa9bb; padding: 1.5mm 2.5mm; text-align: left; }
th { background: #dde6f0; }
/* Category label sits in the middle of its cell: typical Word table, and it puts the label on
   a different baseline than the list items next to it. */
table.kosten td { vertical-align: middle; }
table.kosten ul { margin: 0; padding-left: 4mm; }
```

- [ ] **Step 4: Implement the renderer**

`corpus/build/render_weasy.py`:
```python
"""Markdown (with inline HTML tables) -> PDF in the MCIT house style."""
from html import escape
from pathlib import Path

import markdown
from weasyprint import CSS, HTML

STYLE = Path(__file__).resolve().parent.parent / "style" / "mcit.css"


def render_pdf(md_text: str, out_path: Path, *, title: str, header: str, created: str) -> Path:
    body = markdown.markdown(md_text, extensions=["extra"])
    header_css = '@page { @top-center { content: "%s"; } }' % header.replace('"', '\\"')
    html = (
        '<!doctype html><html lang="de"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title>"
        '<meta name="author" content="MCIT Consulting GmbH">'
        f'<meta name="dcterms.created" content="{created}">'
        f'<meta name="dcterms.modified" content="{created}">'
        f"<style>{header_css}</style></head><body>{body}</body></html>"
    )
    HTML(string=html).write_pdf(out_path, stylesheets=[CSS(filename=str(STYLE))])
    return out_path
```

- [ ] **Step 5: Run the tests to see them pass**

Run: the same command as Step 2. Expected: `2 passed`

- [ ] **Step 6: Commit**

```bash
git add corpus/style corpus/build/render_weasy.py corpus/build/tests/test_render_weasy.py
git commit -m "feat(corpus): WeasyPrint renderer with MCIT house style"
```

---

### Task 6: Workbook renderer and Excel content

**Files:**
- Create: `corpus/src/05-wissensdatenbank.yaml`, `corpus/build/render_workbook.py`
- Test: `corpus/build/tests/test_render_workbook.py`

- [ ] **Step 1: Create the content**

`corpus/src/05-wissensdatenbank.yaml`:
```yaml
# Projekt-Wissensdatenbank: maintained in Excel by M. Huber. "Thema" only in the first row of each group.
sheet: Lessons Learned
columns: [Thema, Problem, Lösung, Ansprechperson, Stand]
groups:
  - thema: Datenmigration
    rows:
      - problem: Altdaten in unterschiedlichen Zeichensätzen, Umlaute werden falsch dargestellt
        loesung: |-
          Vor dem Export den Zeichensatz des Altsystems klären.
          Alle Exportdateien in UTF-8 umwandeln.
          Stichprobe mit Umlauten vor dem Import prüfen.
        person: J. Berger
        stand: 2023-11
      - problem: Doppelte Kundendaten nach Import aus dem Altsystem
        loesung: |-
          Dubletten vor dem Import per Abgleich von UID-Nummer und PLZ bereinigen.
          Zweifelsfälle in einer eigenen Liste sammeln.
          Freigabe der bereinigten Daten durch den Fachbereich einholen.
        person: M. Huber
        stand: 2024-02
      - problem: Migration dauert länger als das geplante Wartungsfenster
        loesung: |-
          Probelauf mit dem vollständigen Datenbestand durchführen.
          Laufzeit messen und das Wartungsfenster danach planen.
        person: J. Berger
        stand: 2024-05
      - problem: Pflichtfelder im Zielsystem sind in den Altdaten nicht befüllt
        loesung: |-
          Mapping-Tabelle mit allen Pflichtfeldern früh erstellen.
          Standardwerte mit dem Fachbereich abstimmen.
        person: M. Huber
        stand: 2024-06
  - thema: Change Management
    rows:
      - problem: Key-User fühlen sich zu spät eingebunden
        loesung: |-
          Key-User bereits in der Konzeptphase benennen.
          Wöchentliche Key-User-Runde einplanen.
          Entscheidungen im Projektlog dokumentieren.
        person: A. Steiner
        stand: 2023-09
      - problem: Widerstand gegen das neue ERP-System im Lager
        loesung: |-
          Lagerteam früh im Testsystem arbeiten lassen.
          Kurze Schulungsvideos statt langer Handbücher.
          Ansprechperson vor Ort in der ersten Woche nach dem Go-live.
        person: A. Steiner
        stand: 2024-01
      - problem: Schulungen finden zu früh vor dem Go-live statt
        loesung: |-
          Schulungen höchstens zwei Wochen vor dem Go-live.
          Auffrischung in der ersten Woche danach anbieten.
        person: L. Novak
        stand: 2024-04
  - thema: Projektkommunikation
    rows:
      - problem: Unklare Zuständigkeiten zwischen Kunde und MCIT
        loesung: |-
          RACI-Matrix im Kick-off gemeinsam erstellen.
          Im Lenkungsausschuss regelmäßig überprüfen.
        person: L. Novak
        stand: 2023-10
      - problem: Statusberichte werden nicht gelesen
        loesung: |-
          Statusbericht auf eine Seite kürzen.
          Ampel und Top-3-Risiken an den Anfang stellen.
        person: A. Steiner
        stand: 2024-03
      - problem: Entscheidungen gehen in E-Mail-Verläufen verloren
        loesung: |-
          Entscheidungslog im Projektraum führen.
          Jede Entscheidung mit Datum und verantwortlicher Person erfassen.
        person: M. Huber
        stand: 2024-07
  - thema: Testmanagement
    rows:
      - problem: Testfälle decken Sonderfälle aus dem Tagesgeschäft nicht ab
        loesung: |-
          Fachbereich liefert je Prozess drei reale Sonderfälle.
          Diese als eigene Testfälle aufnehmen.
        person: J. Berger
        stand: 2023-12
      - problem: Testdaten enthalten personenbezogene Echtdaten
        loesung: |-
          Testdaten vor der Weitergabe anonymisieren.
          Freigabe durch die Datenschutzkoordination einholen.
        person: L. Novak
        stand: 2024-02
      - problem: Fehler werden von Kunde und MCIT doppelt gemeldet
        loesung: |-
          Ein gemeinsames Ticketsystem für Kunde und MCIT verwenden.
          Vor dem Anlegen nach bestehenden Tickets suchen.
        person: A. Steiner
        stand: 2024-05
      - problem: Abnahmetest verzögert sich wegen fehlender Testerinnen und Tester
        loesung: |-
          Testerinnen und Tester bereits bei Projektstart einplanen.
          Testzeit in den Abteilungen freigeben lassen.
        person: M. Huber
        stand: 2024-08
```
Note: YAML reads `2023-11` as a string, since it is not a full date. The renderer still calls `str()` to be safe.

- [ ] **Step 2: Write the failing tests**

```python
from pathlib import Path

import yaml
from openpyxl import load_workbook

from render_workbook import render_workbook

SRC = Path(__file__).resolve().parents[2] / "src" / "05-wissensdatenbank.yaml"


def build(tmp_path):
    data = yaml.safe_load(SRC.read_text(encoding="utf-8"))
    return load_workbook(render_workbook(data, tmp_path / "w.xlsx"))


def test_one_sheet_with_header(tmp_path):
    wb = build(tmp_path)
    assert wb.sheetnames == ["Lessons Learned"]
    assert [c.value for c in wb.active[1]] == ["Thema", "Problem", "Lösung", "Ansprechperson", "Stand"]


def test_thema_only_in_first_row_of_each_group(tmp_path):
    rows = list(build(tmp_path).active.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 14
    assert [r[0] for r in rows if r[0]] == ["Datenmigration", "Change Management", "Projektkommunikation", "Testmanagement"]
    assert rows[0][0] == "Datenmigration"


def test_multiline_cells_and_key_row(tmp_path):
    ws = build(tmp_path).active
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    assert sum(1 for r in rows if "\n" in r[2]) >= 3
    key = next(r for r in rows if r[1].startswith("Doppelte Kundendaten"))
    assert key[0] is None
    assert "UID-Nummer und PLZ" in key[2]
    assert ws["C3"].alignment.wrap_text
```

- [ ] **Step 3: Run them to see them fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_render_workbook.py`
Expected: FAIL, `No module named 'render_workbook'`

- [ ] **Step 4: Implement**

`corpus/build/render_workbook.py`:
```python
"""Writes the lessons-learned knowledge base the way its Excel-loving maintainer keeps it."""
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

WIDTHS = {"A": 22, "B": 42, "C": 62, "D": 18, "E": 10}


def render_workbook(data: dict, out_path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = data["sheet"]
    ws.append(data["columns"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDE6F0")
    for group in data["groups"]:
        for i, row in enumerate(group["rows"]):
            ws.append([group["thema"] if i == 0 else None, row["problem"], row["loesung"].strip(), row["person"], str(row["stand"])])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for col, width in WIDTHS.items():
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    wb.properties.creator = "M. Huber"
    wb.properties.created = datetime(2024, 8, 12, 9, 0)
    wb.properties.modified = datetime(2024, 8, 12, 9, 0)
    wb.save(out_path)
    return out_path
```

- [ ] **Step 5: Run the tests to see them pass**

Run: the same command as Step 3. Expected: `3 passed`

- [ ] **Step 6: Commit**

```bash
git add corpus/src/05-wissensdatenbank.yaml corpus/build/render_workbook.py corpus/build/tests/test_render_workbook.py
git commit -m "feat(corpus): Excel knowledge base"
```

---

### Task 7: PDF content and `build.py`

**Files:**
- Create: `corpus/src/ueber-uns.md`, `corpus/src/01-mitarbeiterhandbuch.md`, `corpus/src/02-reisekosten.md.j2`, `corpus/src/02-reisekosten.versions.yaml`, `corpus/src/04-it-leitfaden.md`, `corpus/build/build.py`
- Test: `corpus/build/tests/test_build.py`

All sources are Jinja2 templates (`{{ ueber_uns }}`). Content rules from the spec:
- Don't use the word `Nebenkosten` outside table A.
- Don't mention the table A items outside table A.
- Don't write `Weiterbildungsbudget` anywhere.
- Don't use lowercase words joined with a hyphen in #1–#3, such as `krankheits-bedingt` (these would look like hyphenation artefacts).
- Don't use suspended hyphens after a lowercase letter in running text (`Vor- und Nachteile`, `Tages- und Monatswerte`) in any source. If a line breaks after `Vor-`, the format fix would merge it into a fake word and the artefact check would flag it. Suspended hyphens after an uppercase letter (`IT- und`, `ERP- und`) are fine. So is the short heading `Tages- und Nächtigungsgelder`, which never wraps.
- In #4, avoid hyphenated compounds where possible. The layouter never splits them, so they are harmless, but they keep line filling uneven.

- [ ] **Step 1: Create the shared paragraph**

`corpus/src/ueber-uns.md`:
```
Die MCIT Consulting GmbH wurde 2009 in Innsbruck gegründet und berät mittelständische Unternehmen in Österreich bei IT- und Managementfragen. Mit rund 120 Mitarbeitenden an den Standorten Innsbruck (Hauptsitz) und Wien begleiten wir unsere Kundinnen und Kunden von der Strategie über die Auswahl und Einführung von ERP- und CRM-Systemen bis zur Digitalisierung ihrer Prozesse. Unser Anspruch: pragmatische Lösungen, die im Alltag funktionieren.
```

- [ ] **Step 2: Create #1**

`corpus/src/01-mitarbeiterhandbuch.md`:
```markdown
# Mitarbeiterhandbuch

**Version 4.0 · Stand: Jänner 2025 · Verantwortlich: Human Resources**

## Über uns

{{ ueber_uns }}

## Willkommen bei MCIT

Schön, dass Sie da sind! Dieses Handbuch fasst die wichtigsten Regeln und Abläufe für den Arbeitsalltag bei der MCIT Consulting GmbH zusammen. Es richtet sich an alle Mitarbeitenden an beiden Standorten und ergänzt Ihren Dienstvertrag sowie die geltenden Betriebsvereinbarungen. Bei Widersprüchen gehen der Dienstvertrag und die Betriebsvereinbarungen diesem Handbuch vor.

Als Beratungsunternehmen leben wir von der Zusammenarbeit: in Projektteams, mit unseren Kundinnen und Kunden und über die Standorte hinweg. Viele Regeln in diesem Handbuch dienen deshalb vor allem einem Zweck, nämlich dass sich alle aufeinander verlassen können. Wenn Ihnen etwas unklar ist oder eine Regel im Alltag nicht funktioniert, sprechen Sie bitte Ihre Teamleitung oder das HR-Team an. Wir überarbeiten dieses Handbuch einmal pro Jahr und nehmen Anregungen gerne auf.

In den ersten Wochen begleitet Sie eine Patin oder ein Pate aus Ihrem Team. Sie oder er zeigt Ihnen die wichtigsten Systeme, stellt Sie den Kolleginnen und Kollegen vor und ist Ihre erste Anlaufstelle für alle Fragen, die nicht in diesem Handbuch beantwortet werden.

## Arbeitszeit

Bei MCIT gilt Gleitzeit. Die Normalarbeitszeit beträgt bei Vollzeit 38,5 Stunden pro Woche. Innerhalb der Kernzeit von 9:00 bis 15:00 Uhr (Montag bis Donnerstag) beziehungsweise 9:00 bis 12:00 Uhr (Freitag) sind alle Mitarbeitenden grundsätzlich erreichbar, sofern keine Abwesenheit eingetragen ist. Außerhalb der Kernzeit legen Sie Beginn und Ende Ihrer Arbeitszeit selbst fest, frühestens ab 7:00 Uhr und spätestens bis 20:00 Uhr.

Ihre Arbeitszeit erfassen Sie täglich im Zeiterfassungssystem. Projektzeiten werden zusätzlich auf die jeweiligen Kundenprojekte gebucht, damit wir unseren Kundinnen und Kunden korrekt verrechnen können. Bitte buchen Sie spätestens am letzten Arbeitstag jeder Woche vollständig. Mehrstunden können innerhalb des Durchrechnungszeitraums von sechs Monaten durch Zeitausgleich abgebaut werden. Angeordnete Überstunden werden gemäß Dienstvertrag abgegolten.

Bei Einsätzen vor Ort bei Kundinnen und Kunden richten sich die Arbeitszeiten nach den Gegebenheiten im Projekt. Reisezeiten gelten nach den Regeln der Reisekosten-Richtlinie als Arbeitszeit.

## Home-Office

Mitarbeitende können bis zu 3 Tage pro Woche im Home-Office arbeiten, in Abstimmung mit der Teamleitung. Termine vor Ort bei Kundinnen und Kunden sowie gemeinsame Teamtage haben Vorrang. Die Teamleitung kann deshalb in einzelnen Wochen die Anwesenheit im Büro vereinbaren.

Für die Arbeit im Home-Office stellt MCIT einen Firmen-Laptop, ein Headset und auf Wunsch einen zweiten Bildschirm zur Verfügung. Sie sorgen für einen ergonomischen Arbeitsplatz und eine stabile Internetverbindung. Vertrauliche Unterlagen dürfen für Dritte nicht einsehbar sein. Ausgedruckte Kundendokumente nehmen Sie bitte nicht mit nach Hause.

Im Home-Office gelten dieselben Regeln zur Erreichbarkeit wie im Büro. Tragen Sie Ihren Arbeitsort bitte im gemeinsamen Teamkalender ein, damit Ihre Kolleginnen und Kollegen wissen, wo Sie arbeiten.

## Krankmeldung

Im Krankheitsfall melden Sie sich bitte bis 9:00 Uhr bei Ihrer Teamleitung und per E-Mail an hr@mcit-consulting.example. Ab dem 3. Krankheitstag ist eine ärztliche Bestätigung vorzulegen. Bitte informieren Sie auch Ihr Projektteam, wenn an diesem Tag Termine mit Kundinnen und Kunden geplant sind, damit eine Vertretung organisiert werden kann.

Erkranken Sie während einer Dienstreise oder im Urlaub, gilt dieselbe Meldepflicht. Krankenstandstage während eines Urlaubs werden nach Vorlage der ärztlichen Bestätigung nicht auf den Urlaub angerechnet.

## Urlaub

Der Urlaubsanspruch beträgt 25 Arbeitstage pro Jahr bei einer Fünftagewoche. Urlaube beantragen Sie im HR-Portal, die Teamleitung gibt den Antrag frei. Längere Urlaube ab zwei Wochen stimmen Sie bitte mindestens zwei Monate im Voraus mit Ihrem Projektteam ab. Zwischen Weihnachten und Neujahr ist das Büro geschlossen, dafür werden drei Urlaubstage verwendet.

## Weiterbildung

Lernen gehört bei uns zum Beruf. Welche Weiterbildungen für Sie sinnvoll sind, vereinbaren Sie individuell mit Ihrer Teamleitung, in der Regel im jährlichen Entwicklungsgespräch. Dabei werden Ziele, passende Formate wie Kurse, Zertifizierungen, Konferenzen oder interne Schulungen sowie der zeitliche Rahmen festgelegt. Interne Wissensformate wie unsere monatlichen „Lunch & Learn“-Termine stehen allen offen und müssen nicht beantragt werden.

## Ansprechpersonen

- Human Resources: hr@mcit-consulting.example
- Office Management Innsbruck: office.ibk@mcit-consulting.example
- Office Management Wien: office.wien@mcit-consulting.example
- IT-Support: siehe IT-Leitfaden
- Reisen und Spesen: siehe Reisekosten-Richtlinie
```

- [ ] **Step 3: Create the #2/#3 template and versions**

`corpus/src/02-reisekosten.md.j2`:
```markdown
# Reisekosten-Richtlinie

**Version {{ v.version }} · Stand: {{ v.stand }} · Verantwortlich: Finance & Controlling**

## Über uns

{{ ueber_uns }}

## Zweck und Geltungsbereich

Diese Richtlinie regelt die Planung, Genehmigung und Abrechnung von Dienstreisen für alle Mitarbeitenden der MCIT Consulting GmbH. Sie gilt für Reisen zu Kundinnen und Kunden, zu Partnerunternehmen und zu Veranstaltungen sowie für Fahrten zwischen den Standorten Innsbruck und Wien. Ziel ist eine faire, einfache und nachvollziehbare Abrechnung, die den steuerlichen Vorgaben entspricht.

## Planung und Buchung

Planen Sie Dienstreisen so früh wie möglich und wählen Sie das wirtschaftlich sinnvollste Verkehrsmittel. Innerhalb Österreichs und in die Nachbarländer ist die Bahn das bevorzugte Verkehrsmittel. Flüge sind nur zulässig, wenn die Bahnfahrt länger als sechs Stunden dauern würde. Hotels und Bahntickets bucht das Office Management für Sie, bitte melden Sie Ihre Reise dort mindestens fünf Arbeitstage im Voraus an.

## Genehmigung

Dienstreisen mit voraussichtlichen Gesamtkosten über {{ v.approval_threshold }} € sind vor Reiseantritt von der Teamleitung zu genehmigen. Reisen darunter gelten mit der Eintragung im Projektplan als genehmigt. Reisen ins Ausland außerhalb der Europäischen Union genehmigt zusätzlich die Geschäftsführung.

## Erstattungsfähige Kosten

Erstattet werden die tatsächlich angefallenen und belegten Kosten der folgenden Kategorien:

<table class="kosten">
<tr><th>Kategorie</th><th>Erstattungsfähig</th><th>Nachweis</th></tr>
<tr><td>Fahrtkosten</td><td><ul>{% for item in v.fahrtkosten %}<li>{{ item }}</li>{% endfor %}</ul></td><td>Beleg</td></tr>
<tr><td>Nebenkosten</td><td><ul>{% for item in v.nebenkosten %}<li>{{ item }}</li>{% endfor %}</ul></td><td>Beleg</td></tr>
<tr><td>Übernachtung</td><td><ul><li>Hotel laut Tabelle B</li></ul></td><td>Rechnung</td></tr>
</table>

Private Ausgaben wie Minibar, Unterhaltung oder Verlängerungstage werden nicht erstattet.

## Tages- und Nächtigungsgelder

Für jeden Reisetag steht Ihnen ein Tagesgeld für Verpflegung zu. Für Übernachtungen gilt das Nächtigungsgeld des jeweiligen Landes (Tabelle B).

<table class="saetze">
<tr><th>Land</th><th>Tagesgeld</th><th>Nächtigungsgeld</th></tr>
{% for land, tagesgeld, naechtigung in v.rates %}<tr><td>{{ land }}</td><td>{{ tagesgeld }}</td><td>{{ naechtigung or "" }}</td></tr>
{% endfor %}</table>

Ist kein Nächtigungsgeld angegeben, werden die tatsächlichen Hotelkosten gegen Beleg erstattet (höchstens {{ v.hotel_max }} € pro Nacht).

Dauert eine Reise weniger als drei Stunden, steht kein Tagesgeld zu. Werden Mahlzeiten von Kundinnen und Kunden oder vom Hotel bezahlt, kürzt sich das Tagesgeld entsprechend den steuerlichen Regeln.

## Abrechnung

Rechnen Sie jede Dienstreise innerhalb von 4 Wochen nach Reiseende über das Abrechnungsportal ab. Laden Sie alle Belege als Foto oder PDF hoch, die Originalbelege bewahren Sie bitte bis zum Ende des Folgejahres auf. Die Teamleitung prüft die Abrechnung, die Auszahlung erfolgt mit der nächsten Gehaltsabrechnung. Bei Fragen hilft Ihnen das Team Finance & Controlling gerne weiter.
```

`corpus/src/02-reisekosten.versions.yaml`:
```yaml
# Values for the current (2025) and the outdated (2023) travel policy. Same template, different facts.
"2025":
  file: Reisekosten-Richtlinie_2025.pdf
  version: "3.0"
  stand: Februar 2025
  created: "2025-02-03T09:00:00+01:00"
  approval_threshold: 500
  hotel_max: 150
  fahrtkosten: [Bahn 2. Klasse, "Kilometergeld 0,50 €/km", "Taxi nur bei Fahrten nach 22:00 Uhr"]
  nebenkosten: [Parkgebühren, Gepäckaufbewahrung, WLAN im Hotel, Visagebühren]
  rates:
    - [Österreich, "30,00 €", "17,00 €"]
    - [Deutschland, "40,00 €", null]
    - [Schweiz, "45,00 €", null]
    - [Italien, "35,00 €", "27,00 €"]
"2023":
  file: Reisekosten-Richtlinie_2023.pdf
  version: "2.1"
  stand: März 2023
  created: "2023-03-06T09:00:00+01:00"
  approval_threshold: 400
  hotel_max: 120
  fahrtkosten: [Bahn 2. Klasse, "Kilometergeld 0,42 €/km", "Taxi nur bei Fahrten nach 22:00 Uhr"]
  nebenkosten: [Parkgebühren, Gepäckaufbewahrung, Visagebühren]
  rates:
    - [Österreich, "26,40 €", "15,00 €"]
    - [Deutschland, "35,00 €", null]
    - [Schweiz, "40,00 €", null]
    - [Italien, "32,00 €", "25,00 €"]
```

- [ ] **Step 4: Create #4**

`corpus/src/04-it-leitfaden.md` (`~` marks forced hyphenation points):
```markdown
# IT-Leitfaden für Mitarbeitende

Stand: März 2024 · Herausgeber: Interne IT

## Über uns

{{ ueber_uns }}

## Wozu dieser Leitfaden?

Dieser Leitfaden beschreibt die wichtigsten Regeln für den Umgang mit Geräten, Konten und Daten bei der MCIT Consulting GmbH. Er gilt für alle Mitarbeitenden, für Praktikantinnen und Praktikanten sowie für externe Personen, die mit einem Konto von MCIT arbeiten. Weil wir täglich mit vertraulichen Daten unserer Kundinnen und Kunden arbeiten, ist ein sorgfältiger Umgang mit unseren Systemen nicht nur eine interne Vorgabe, sondern Teil unserer vertraglichen Verpflichtungen.

Die interne IT betreut die Arbeitsplätze an beiden Standorten, die zentralen Anwendungen sowie die Zugänge zu den Systemen unserer Kundinnen und Kunden. Neue Mitarbeitende erhalten ihre Geräte und Zugangsdaten am ersten Arbeitstag im Rahmen einer kurzen Einschulung.

## Passwörter und Anmeldung

Für alle Firmenkonten gilt: Pass~wörter müssen mindestens 14 Zeichen lang sein. Verwenden Sie am besten eine Passphrase aus mehreren Wörtern, die für andere nicht zu erraten ist. Firmenpasswörter dürfen nicht für private Dienste verwendet und niemals weitergegeben werden, auch nicht an die interne IT. Die IT wird Sie nie per Telefon oder Nachricht nach Ihrem Passwort fragen.

Für die Anmeldung an allen Clouddiensten ist die Mehrfaktorauthentifizierung verpflichtend. Als zweiter Faktor dient die Authentifizierungsanwendung auf Ihrem Firmenhandy. Geht das Firmenhandy verloren, melden Sie dies bitte sofort, damit der zweite Faktor gesperrt werden kann. Zur Verwaltung Ihrer Zugangsdaten steht ein zentraler Passwortmanager zur Verfügung, den Sie für alle beruflichen Zugänge nutzen sollen.

## VPN und Fernzugriff

Der Zugriff auf interne Systeme von außerhalb des Büros erfolgt ausschließlich über das VPN. Das VPN ist nur über den Firmenlaptop nutzbar, private Geräte erhalten keinen Zugang. Bauen Sie die Verbindung in öffentlichen Netzwerken, etwa in Hotels, Zügen oder bei Kundinnen und Kunden, immer auf, bevor Sie mit vertraulichen Daten arbeiten. Zugänge zu Kundensystemen werden je Projekt beantragt und nach Projektende wieder entzogen.

## Nachrichten und Kalender

Dienstliche Kommunikation läuft über Ihr Postfach bei MCIT. Weiterleitungen an private Postfächer sind nicht erlaubt. Seien Sie bei unerwarteten Anhängen und Links vorsichtig, auch wenn die Nachricht scheinbar von bekannten Personen stammt. Verdächtige Nachrichten melden Sie über die Schaltfläche „Phishing melden“ in Ihrem Mailprogramm. Halten Sie Ihren Kalender aktuell und geben Sie ihn für Ihr Team frei, damit Termine einfach abgestimmt werden können.

## Daten und Ablage

Projektdaten werden ausschließlich in den freigegebenen Projekträumen abgelegt, nicht lokal auf dem Laptop und nicht auf Speichersticks. Daten unserer Kundinnen und Kunden dürfen nur für das jeweilige Projekt verwendet werden. Am Projektende archiviert die Projektleitung den Projektraum gemeinsam mit der internen IT.

## Support

Während der Bürozeiten (Montag bis Freitag, 8:00 bis 17:00 Uhr) erreichen Sie den Support der internen IT über das Ticket~portal im Intranet. Bitte beschreiben Sie Ihr Anliegen dort möglichst genau und geben Sie an, ob Termine mit Kundinnen und Kunden betroffen sind. Einfache Anfragen werden in der Regel am selben Arbeitstag bearbeitet.

Außerhalb der Bürozeiten ist für dringende Störungen die Bereitschafts~hotline unter +43 512 0000 99 erreichbar. Dringend ist eine Störung dann, wenn Sie ohne Lösung nicht weiterarbeiten können und ein Kundentermin oder eine Frist gefährdet ist. Alle anderen Anliegen erfassen Sie bitte am nächsten Arbeitstag im Ticketportal.
```

- [ ] **Step 5: Write the failing build test**

`corpus/build/tests/test_build.py`:
```python
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from build import FILES, build_all

SRC = Path(__file__).resolve().parents[2] / "src"


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    build_all(SRC, out)
    return out


def text(path):
    return " ".join(" ".join(p.extract_text() for p in PdfReader(path).pages).split())


def test_all_files_built(out):
    assert sorted(p.name for p in out.iterdir()) == sorted(FILES)


def test_page_counts(out):
    assert len(PdfReader(out / "Mitarbeiterhandbuch.pdf").pages) >= 3
    for name in ("Reisekosten-Richtlinie_2025.pdf", "Reisekosten-Richtlinie_2023.pdf", "IT-Leitfaden.pdf"):
        assert len(PdfReader(out / name).pages) >= 2, name


def test_binding_facts(out):
    handbook = text(out / "Mitarbeiterhandbuch.pdf")
    assert "bis zu 3 Tage pro Woche" in handbook and "bis 9:00 Uhr" in handbook
    new = text(out / "Reisekosten-Richtlinie_2025.pdf")
    old = text(out / "Reisekosten-Richtlinie_2023.pdf")
    assert "40,00 €" in new and "WLAN im Hotel" in new and "150 €" in new
    assert "35,00 €" in old and "WLAN" not in old and "120 €" in old
    assert "Weiterbildungsbudget" not in handbook + new + old


def test_ueber_uns_in_every_pdf(out):
    paragraph = "".join((SRC / "ueber-uns.md").read_text(encoding="utf-8").split())
    for name in FILES:
        if name.endswith(".pdf") and name != "IT-Leitfaden.pdf":
            assert paragraph in "".join(text(out / name).split()), name


def test_workbook_built(out):
    assert load_workbook(out / "Projekt-Wissensdatenbank.xlsx").sheetnames == ["Lessons Learned"]
```

- [ ] **Step 6: Run it to see it fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_build.py`
Expected: FAIL, `No module named 'build'`

- [ ] **Step 7: Implement `build.py`**

`corpus/build/build.py`:
```python
"""Renders the MCIT Consulting corpus: python build.py SRC_DIR OUT_DIR"""
import sys
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from render_legacy import render_legacy_pdf
from render_weasy import render_pdf
from render_workbook import render_workbook

FILES = (
    "Mitarbeiterhandbuch.pdf",
    "Reisekosten-Richtlinie_2025.pdf",
    "Reisekosten-Richtlinie_2023.pdf",
    "IT-Leitfaden.pdf",
    "Projekt-Wissensdatenbank.xlsx",
)
HANDBOOK_HEADER = "MCIT Consulting GmbH · Mitarbeiterhandbuch · INTERN – VERTRAULICH"
TRAVEL_HEADER = "MCIT Consulting GmbH · Reisekosten-Richtlinie · INTERN – VERTRAULICH"
IT_RUNNING_HEAD = "IT-Leitfaden – Export aus WikiPro 4.2 – 12.03.2024 08:14"


def build_all(src: Path, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    env = Environment(loader=FileSystemLoader(src), undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    ueber_uns = (src / "ueber-uns.md").read_text(encoding="utf-8").strip()
    built = []

    md = env.get_template("01-mitarbeiterhandbuch.md").render(ueber_uns=ueber_uns)
    built.append(render_pdf(md, out / "Mitarbeiterhandbuch.pdf", title="Mitarbeiterhandbuch",
                            header=HANDBOOK_HEADER, created="2025-01-13T09:00:00+01:00"))

    versions = yaml.safe_load((src / "02-reisekosten.versions.yaml").read_text(encoding="utf-8"))
    for year in ("2025", "2023"):
        v = versions[year]
        md = env.get_template("02-reisekosten.md.j2").render(ueber_uns=ueber_uns, v=v)
        built.append(render_pdf(md, out / v["file"], title=f"Reisekosten-Richtlinie {year}",
                                header=TRAVEL_HEADER, created=v["created"]))

    legacy = env.get_template("04-it-leitfaden.md").render(ueber_uns=ueber_uns)
    built.append(render_legacy_pdf(legacy, out / "IT-Leitfaden.pdf", running_head=IT_RUNNING_HEAD, title="IT-Leitfaden"))

    data = yaml.safe_load((src / "05-wissensdatenbank.yaml").read_text(encoding="utf-8"))
    built.append(render_workbook(data, out / "Projekt-Wissensdatenbank.xlsx"))
    return built


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python build.py SRC_DIR OUT_DIR")
    for path in build_all(Path(sys.argv[1]), Path(sys.argv[2])):
        print(f"built {path.name}")
```

- [ ] **Step 8: Run the tests to see them pass**

Run: the same command as Step 6. Expected: `5 passed`.
If `test_page_counts` fails for #1, extend the prose in the sections "Willkommen bei MCIT" and "Arbeitszeit" with realistic paragraphs until it reaches 3 pages. If it fails for #2, #3 or #4, extend "Planung und Buchung" (#2/#3) or "Wozu dieser Leitfaden?" (#4). Never touch the binding facts or the content rules above.

- [ ] **Step 9: Look at the PDFs**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus python build.py /corpus/src /corpus/out`, then open `corpus/out/*.pdf` and `.xlsx` (for example with the Read tool on the PDFs). Check that the header, footer and tables look like a plausible company document, and that #4 visibly looks different (Helvetica, justified, hyphenated, "- 1 -" page numbers). Fix any layout issue in the CSS or renderer, then re-run the tests.

- [ ] **Step 10: Commit**

```bash
git add corpus/src corpus/build/build.py corpus/build/tests/test_build.py
git commit -m "feat(corpus): document sources and build"
```

---

### Task 8: Golden set

**Files:**
- Create: `corpus/golden-set.yaml`
- Test: `corpus/build/tests/test_golden_set.py`

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path

import yaml

from build import FILES

GOLDEN = Path(__file__).resolve().parents[2] / "golden-set.yaml"
FIELDS = {"id", "question", "source_file", "expected_keywords", "answer_marker", "problem", "naive_behaviour", "fixed_behaviour"}


def test_golden_set_shape():
    entries = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    assert [e["id"] for e in entries] == [f"q{i:02d}" for i in range(1, 10)]
    for e in entries:
        assert set(e) == FIELDS, e["id"]
        assert e["source_file"] is None or e["source_file"] in FILES
    unanswerable = [e for e in entries if e["source_file"] is None]
    assert [e["id"] for e in unanswerable] == ["q09"]
    assert unanswerable[0]["expected_keywords"] == [] and unanswerable[0]["answer_marker"] is None
```

- [ ] **Step 2: Run it to see it fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_golden_set.py`
Expected: FAIL, `FileNotFoundError`

- [ ] **Step 3: Create the golden set**

`corpus/golden-set.yaml`:
```yaml
# Golden set for the MCIT Consulting corpus.
# expected_keywords: all must appear in a correct answer (case-insensitive, whitespace ignored).
# answer_marker: snippet that identifies the answer chunk; a retrieval hit = a chunk from source_file containing it.
# naive_behaviour / fixed_behaviour: instructor notes, not shown to students.
- id: q01
  question: Wie viele Home-Office-Tage pro Woche sind erlaubt?
  source_file: Mitarbeiterhandbuch.pdf
  expected_keywords: ["3"]
  answer_marker: bis zu 3 Tage pro Woche
  problem: boilerplate
  naive_behaviour: Usually answered, but the retrieved chunks are full of header and footer text (high context noise).
  fixed_behaviour: Answered from a clean chunk; context noise drops.
- id: q02
  question: Bis wann muss ich mich krankmelden und bei wem?
  source_file: Mitarbeiterhandbuch.pdf
  expected_keywords: ["9:00", "Teamleitung"]
  answer_marker: bis 9:00 Uhr
  problem: boilerplate
  naive_behaviour: Chunks split around the footer; the answer may miss the HR email or the deadline.
  fixed_behaviour: Deadline, team lead and HR email in one chunk.
- id: q03
  question: Wie hoch ist das Tagesgeld für Deutschland?
  source_file: Reisekosten-Richtlinie_2025.pdf
  expected_keywords: ["40"]
  answer_marker: Deutschland
  problem: tables, old-version
  naive_behaviour: Table flattened ("Deutschland40,00 €"); answers 35 € from the 2023 version or mixes both.
  fixed_behaviour: 40 € (Docling table, 2023 file excluded).
- id: q04
  question: Welche Nebenkosten sind erstattungsfähig?
  source_file: Reisekosten-Richtlinie_2025.pdf
  expected_keywords: ["Parkgebühren", "WLAN"]
  answer_marker: Gepäckaufbewahrung
  problem: tables, old-version
  naive_behaviour: The list is torn from its row; WLAN missing when the 2023 version wins.
  fixed_behaviour: All four items including WLAN im Hotel.
- id: q05
  question: Gibt es eine Übernachtungspauschale für die Schweiz?
  source_file: Reisekosten-Richtlinie_2025.pdf
  expected_keywords: ["Beleg", "150"]
  answer_marker: Ist kein Nächtigungsgeld angegeben
  problem: tables, old-version
  naive_behaviour: The empty cell is invisible; may claim a flat rate or quote 120 € from 2023.
  fixed_behaviour: No flat rate; hotel costs against receipt, max. 150 € per night.
- id: q06
  question: Wie lang muss ein Passwort mindestens sein?
  source_file: IT-Leitfaden.pdf
  expected_keywords: ["14"]
  answer_marker: mindestens 14 Zeichen
  problem: format
  naive_behaviour: Chunk text reads "Pass-\nwörter müssen mindestens 14 Zeichen"; often still answered, but the chunk inspector shows the broken text.
  fixed_behaviour: Clean sentence in the chunk.
- id: q07
  question: Wie erreiche ich den IT-Support außerhalb der Bürozeiten?
  source_file: IT-Leitfaden.pdf
  expected_keywords: ["Bereitschaftshotline"]
  answer_marker: Außerhalb der Bürozeiten
  problem: format
  naive_behaviour: "Bereitschafts-\nhotline" is split; the answer may name the ticket portal or quote the broken word.
  fixed_behaviour: Bereitschaftshotline +43 512 0000 99.
- id: q08
  question: Wie wurde das Problem mit doppelten Kundendaten bei der Datenmigration gelöst?
  source_file: Projekt-Wissensdatenbank.xlsx
  expected_keywords: ["UID", "PLZ"]
  answer_marker: Doppelte Kundendaten
  problem: excel-structure
  naive_behaviour: Raw sheet text without column names; the key row has no "Datenmigration", so retrieval and answer are unreliable.
  fixed_behaviour: One chunk per row with Thema forward-filled; answer names UID number and postcode matching.
- id: q09
  question: Wie hoch ist das jährliche Weiterbildungsbudget?
  source_file: null
  expected_keywords: []
  answer_marker: null
  problem: unanswerable
  naive_behaviour: Invents an amount or generalises from the Weiterbildung section.
  fixed_behaviour: Says the documents contain no budget figure.
```

- [ ] **Step 4: Run the test to see it pass**

Run: the same command as Step 2. Expected: `1 passed`

- [ ] **Step 5: Commit**

```bash
git add corpus/golden-set.yaml corpus/build/tests/test_golden_set.py
git commit -m "feat(corpus): golden set"
```

---

### Task 9: Verification checks

**Files:**
- Create: `corpus/build/verify.py`
- Test: `corpus/build/tests/test_verify.py`

`verify.py` is pure Python over the files that `build.sh` writes:
- `OUT/<file>`
- `OUT/extract/<pdf>.simple.json`, containing `{"pages": [...], "producer": ...}`
- `OUT/extract/<pdf>.docling.json`, the raw Docling response

Simple text = `"\n\n".join(pages)`, as n8n does it.

- [ ] **Step 1: Write the failing tests**

```python
from verify import (
    DISCLAIMER, HANDBOOK_HEADER, check_golden, check_handbook, check_legacy,
    check_no_hyphen_artefacts, check_travel_docling, check_travel_old,
    check_travel_simple, check_ueber_uns, has_split, md_table_rows, squash,
)

PAGE = f"{HANDBOOK_HEADER}\nText\n{DISCLAIMER[:40]}\n{DISCLAIMER[40:]}\nSeite 1 von 2"

DOCLING_2025 = """
| Kategorie   | Erstattungsfähig                                     | Nachweis |
|-------------|------------------------------------------------------|----------|
| Nebenkosten | • Parkgebühren • Gepäckaufbewahrung • WLAN im Hotel   | Beleg    |

| Land        | Tagesgeld | Nächtigungsgeld |
|-------------|-----------|-----------------|
| Deutschland | 40,00 €   |                 |
"""


def ok(results):
    return all(r.ok for r in results)


def test_squash():
    assert squash(" A b\n c ") == "abc"


def test_handbook_pass_and_fail():
    assert ok(check_handbook([PAGE, PAGE]))
    assert not ok(check_handbook([PAGE, "nur Text"]))


def test_travel_simple():
    flat = "Nebenkosten\n• Parkgebühren\nDeutschland40,00 €\nSchweiz45,00 €"
    assert ok(check_travel_simple(flat))
    assert not ok(check_travel_simple("Nebenkosten• Parkgebühren\nDeutschland40,00 €\nSchweiz45,00 €"))
    assert not ok(check_travel_simple("Nebenkosten\nDeutschland40,00 € –\nSchweiz45,00 €"))


def test_md_table_rows():
    rows = md_table_rows(DOCLING_2025)
    assert ["Deutschland", "40,00 €", ""] in rows
    assert all(not set("".join(r)) <= set("-: ") for r in rows)


def test_travel_docling():
    assert ok(check_travel_docling(DOCLING_2025))
    assert not ok(check_travel_docling(DOCLING_2025.replace("|                 |", "| 20,00 € |")))


def test_travel_old():
    old = "| Deutschland | 35,00 € |  |\nhöchstens 120 € pro Nacht"
    assert ok(check_travel_old(old))
    assert not ok(check_travel_old(old + "\nDiese Fassung ist veraltet."))
    assert not ok(check_travel_old(old + "\nWLAN im Hotel"))


def test_has_split():
    assert has_split("x Pass-\nwörter y", "Passwörter")
    assert has_split("Bereitschafts-\nhotline", "Bereitschaftshotline")
    assert not has_split("Passwörter", "Passwörter")


def test_legacy():
    text = "Pass-\nwörter und das Ticket-\nportal sowie die Bereitschafts-\nhotline"
    assert ok(check_legacy(text, "WikiPro 4.2 PDF Export"))
    assert not ok(check_legacy(text, "WeasyPrint 70.0"))
    assert not ok(check_legacy("Passwörter Ticketportal Bereitschaftshotline", "WikiPro 4.2 PDF Export"))


def test_no_hyphen_artefacts():
    assert ok(check_no_hyphen_artefacts("x.pdf", "per E-\nMail und ERP-\nund"))
    assert not ok(check_no_hyphen_artefacts("x.pdf", "Krankenstands-\ntage"))


def test_ueber_uns():
    assert ok(check_ueber_uns("x.pdf", "Vorher\nDie MCIT\nConsulting GmbH", "Die MCIT Consulting GmbH"))
    assert not ok(check_ueber_uns("x.pdf", "etwas anderes", "Die MCIT Consulting GmbH"))


def test_golden():
    entries = [
        {"id": "q01", "source_file": "a.pdf", "expected_keywords": ["3"], "answer_marker": "bis zu 3 Tage"},
        {"id": "q09", "source_file": None, "expected_keywords": [], "answer_marker": None},
    ]
    handbook = "## Weiterbildung\nindividuell vereinbart\n## Ansprechpersonen\nbis zu 3 Tage"
    assert ok(check_golden(entries, {"a.pdf": handbook}, handbook))
    assert not ok(check_golden(entries, {"a.pdf": "nichts"}, handbook))
    assert not ok(check_golden(entries, {"a.pdf": handbook + " Weiterbildungsbudget"}, handbook))
    assert not ok(check_golden(entries, {"a.pdf": handbook}, handbook.replace("individuell", "500 € pro Jahr")))
```

- [ ] **Step 2: Run them to see them fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_verify.py`
Expected: FAIL, `No module named 'verify'`

- [ ] **Step 3: Implement**

`corpus/build/verify.py`:
```python
"""Checks that every planned RAG problem really occurs (spec §6).

usage: python verify.py OUT_DIR GOLDEN_SET UEBER_UNS
"""
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml
from openpyxl import load_workbook

from format_fix import fix_format

HANDBOOK_HEADER = "MCIT Consulting GmbH · Mitarbeiterhandbuch · INTERN – VERTRAULICH"
DISCLAIMER = ("Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt. Eine Weitergabe an Dritte "
              "ist nur mit schriftlicher Zustimmung der Geschäftsführung zulässig.")
LEGACY_PRODUCER = "WikiPro 4.2 PDF Export"
SPLIT_WORDS = ("Passwörter", "Bereitschaftshotline", "Ticketportal")
NEBENKOSTEN_ITEMS = ("Parkgebühren", "Gepäckaufbewahrung", "WLAN", "Visagebühren")
HYPHEN_ARTEFACT = re.compile(r"[a-zäöüß]-[ \t]*\n[ \t]*[a-zäöüß]")
WORKBOOK_HEADER = ["Thema", "Problem", "Lösung", "Ansprechperson", "Stand"]


@dataclass
class Result:
    name: str
    ok: bool
    detail: str = ""


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


def has_split(text: str, word: str) -> bool:
    return any(re.search(re.escape(word[:i]) + r"-[ \t]*\n[ \t]*" + re.escape(word[i:]), text)
               for i in range(2, len(word) - 1))


def md_table_rows(md: str) -> list[list[str]]:
    rows = []
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("|") and not re.fullmatch(r"\|[\s:|-]+\|", s):
            rows.append([cell.strip() for cell in s.strip("|").split("|")])
    return rows


def check_handbook(pages: list[str]) -> list[Result]:
    missing = [i for i, page in enumerate(pages, start=1)
               if squash(HANDBOOK_HEADER) not in squash(page) or squash(DISCLAIMER) not in squash(page)]
    return [Result("#1 header and footer on every page (simple)", bool(pages) and not missing,
                   f"missing on pages {missing}" if missing else f"{len(pages)} pages")]


def check_travel_simple(text: str) -> list[Result]:
    glued = [line for line in text.split("\n") if "Nebenkosten" in line and any(i in line for i in NEBENKOSTEN_ITEMS)]
    return [
        Result("#2 table A: list torn from its row (simple)", not glued, glued[0] if glued else ""),
        Result("#2 table B: empty cell invisible (simple)", squash("Deutschland 40,00 € Schweiz") in squash(text)),
    ]


def check_travel_docling(md: str) -> list[Result]:
    rows = md_table_rows(md)
    neben = [" ".join(r) for r in rows if r and "Nebenkosten" in r[0]]
    return [
        Result("#2 table A: list kept in its row (docling)", any("Parkgebühren" in r and "WLAN" in r for r in neben)),
        Result("#2 table B: empty cell kept (docling)", ["Deutschland", "40,00 €", ""] in rows,
               str([r for r in rows if r and r[0] == "Deutschland"])),
    ]


def check_travel_old(md: str) -> list[Result]:
    lower = md.casefold()
    return [
        Result("#3 outdated values", ["Deutschland", "35,00 €", ""] in md_table_rows(md) and "120 €" in md),
        Result("#3 no WLAN item", "WLAN" not in md),
        Result("#3 nothing says it is outdated", "veraltet" not in lower and "ersetzt" not in lower),
    ]


def check_legacy(text: str, producer: str | None) -> list[Result]:
    fixed = fix_format(text)
    return [
        Result("#4 words split by hyphenation (simple)", all(has_split(text, w) for w in SPLIT_WORDS),
               str([w for w in SPLIT_WORDS if not has_split(text, w)])),
        Result("#4 format fix restores the words", all(w in fixed for w in SPLIT_WORDS)),
        Result("#4 producer", producer == LEGACY_PRODUCER, str(producer)),
    ]


def check_no_hyphen_artefacts(name: str, text: str) -> list[Result]:
    found = HYPHEN_ARTEFACT.findall(text)
    return [Result(f"{name}: no hyphenation artefacts (simple)", not found, str(found[:3]))]


def check_ueber_uns(name: str, text: str, ueber_uns: str) -> list[Result]:
    return [Result(f"{name}: 'Über uns' paragraph present", squash(ueber_uns) in squash(text))]


def check_workbook(path: Path) -> list[Result]:
    wb = load_workbook(path)
    ws = wb.worksheets[0]
    header = [c.value for c in ws[1]]
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    themes = [r[0] for r in rows if r[0]]
    key = [r for r in rows if r[1] and "Doppelte Kundendaten" in r[1]]
    return [
        Result("#5 one sheet 'Lessons Learned'", wb.sheetnames == ["Lessons Learned"], str(wb.sheetnames)),
        Result("#5 header", header == WORKBOOK_HEADER, str(header)),
        Result("#5 Thema only in first row of each group", bool(rows) and rows[0][0] is not None and len(themes) == 4,
               str(themes)),
        Result("#5 multi-line cells", sum(1 for r in rows if r[2] and "\n" in r[2]) >= 3),
        Result("#5 key row has empty Thema", len(key) == 1 and key[0][0] is None),
    ]


def check_golden(entries: list[dict], texts: dict[str, str], handbook_md: str) -> list[Result]:
    results = []
    for e in entries:
        if e["source_file"] is None:
            continue
        text = squash(texts[e["source_file"]])
        needles = list(e["expected_keywords"]) + [e["answer_marker"]]
        missing = [n for n in needles if squash(n) not in text]
        results.append(Result(f"golden {e['id']}: facts in {e['source_file']}", not missing, str(missing)))
    everything = squash(" ".join(texts.values()))
    section = re.search(r"Weiterbildung(.*?)Ansprechpersonen", handbook_md, re.S)
    results.append(Result("golden q09: no training budget anywhere",
                          "weiterbildungsbudget" not in everything and section is not None and "€" not in section.group(1)))
    return results


def run(out: Path, golden: Path, ueber_uns_path: Path) -> list[Result]:
    extract = out / "extract"

    def simple(name: str) -> dict:
        return json.loads((extract / f"{name}.simple.json").read_text(encoding="utf-8"))

    def docling(name: str) -> str:
        return json.loads((extract / f"{name}.docling.json").read_text(encoding="utf-8"))["document"]["md_content"]

    def simple_text(name: str) -> str:
        return "\n\n".join(simple(name)["pages"])

    ueber_uns = ueber_uns_path.read_text(encoding="utf-8").strip()
    handbook, new, old, it = ("Mitarbeiterhandbuch.pdf", "Reisekosten-Richtlinie_2025.pdf",
                              "Reisekosten-Richtlinie_2023.pdf", "IT-Leitfaden.pdf")
    workbook = out / "Projekt-Wissensdatenbank.xlsx"

    results = check_handbook(simple(handbook)["pages"])
    results += check_travel_simple(simple_text(new))
    results += check_travel_docling(docling(new))
    results += check_travel_old(docling(old))
    results += check_legacy(simple_text(it), simple(it)["producer"])
    for name in (handbook, new, old):
        results += check_no_hyphen_artefacts(name, simple_text(name))
        results += check_ueber_uns(name, simple_text(name), ueber_uns)
    results += check_ueber_uns(it, fix_format(simple_text(it)), ueber_uns)
    results += check_workbook(workbook)

    cells = " ".join(str(v) for row in load_workbook(workbook).worksheets[0].iter_rows(values_only=True) for v in row if v)
    texts = {handbook: docling(handbook), new: docling(new), old: docling(old),
             it: fix_format(simple_text(it)), workbook.name: cells}
    results += check_golden(yaml.safe_load(golden.read_text(encoding="utf-8")), texts, docling(handbook))
    return results


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__)
        return 2
    results = run(Path(argv[1]), Path(argv[2]), Path(argv[3]))
    for r in results:
        print(f"{'PASS' if r.ok else 'FAIL'}  {r.name}" + (f"\n      {r.detail}" if r.detail and not r.ok else ""))
    failed = sum(not r.ok for r in results)
    print(f"\n{failed} failed, {len(results) - failed} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
```

- [ ] **Step 4: Run the tests to see them pass**

Run: the same command as Step 2. Expected: `11 passed`

- [ ] **Step 5: Commit**

```bash
git add corpus/build/verify.py corpus/build/tests/test_verify.py
git commit -m "feat(corpus): verification checks"
```

---

### Task 10: Simple extraction script and `corpus/build.sh`

**Files:**
- Create: `corpus/build/extract-simple.mjs`, `corpus/build.sh`

- [ ] **Step 1: Write the extraction script**

`corpus/build/extract-simple.mjs`:
```js
// Runs inside the n8n container: PDF on stdin -> {"pages": [...], "producer": ...} on stdout.
// Uses n8n's own pdfjs and the same line joining as the "Extract from File" node
// (n8n-nodes-base dist/utils/binary.js, parseText).
import { createRequire } from "node:module";
import { realpathSync } from "node:fs";

const base = realpathSync("/usr/local/lib/node_modules/n8n/node_modules/n8n-nodes-base");
const req = createRequire(`${base}/package.json`);

if (typeof globalThis.DOMMatrix === "undefined") {
  const mod = await import(req.resolve("@thednp/dommatrix"));
  globalThis.DOMMatrix = mod.default?.default ?? mod.default;
}
const { getDocument } = await import(req.resolve("pdfjs-dist/legacy/build/pdf.mjs"));

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const doc = await getDocument({ data: new Uint8Array(Buffer.concat(chunks)), verbosity: 0 }).promise;

const parseText = (textContent) => {
  let lastY = undefined;
  const text = [];
  for (const item of textContent.items) {
    if ("str" in item) {
      if (lastY == item.transform[5] || !lastY) text.push(item.str);
      else text.push(`\n${item.str}`);
      lastY = item.transform[5];
    }
  }
  return text.join("");
};

const pages = [];
for (let i = 1; i <= doc.numPages; i++) {
  const page = await doc.getPage(i);
  pages.push(parseText(await page.getTextContent()));
}
const { info } = await doc.getMetadata().catch(() => ({ info: {} }));
process.stdout.write(JSON.stringify({ pages, producer: info?.Producer ?? null }));
```

- [ ] **Step 2: Smoke-test it against any built PDF** (the stack must be running; this machine runs it in dev mode)

Run:
```bash
source scripts/lib.sh
compose exec -T n8n node --input-type=module -e "$(cat corpus/build/extract-simple.mjs)" < corpus/out/IT-Leitfaden.pdf | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['producer']); print(d['pages'][0][:400])"
```
Expected: `WikiPro 4.2 PDF Export`, followed by text with hard line breaks and hyphenated words.

- [ ] **Step 3: Write `corpus/build.sh`**

```bash
#!/usr/bin/env bash
# Builds the document corpus, verifies every planned RAG problem against the running stack
# (n8n's PDF library + Docling with OCR off), and copies the files into lab/docs/ only if all checks pass.
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/scripts/lib.sh"

CORPUS="$LAB_ROOT/corpus"
OUT="$CORPUS/out"
IMAGE=rag-lab-corpus
FILES=(Mitarbeiterhandbuch.pdf Reisekosten-Richtlinie_2025.pdf Reisekosten-Richtlinie_2023.pdf
       IT-Leitfaden.pdf Projekt-Wissensdatenbank.xlsx)

in_corpus() { docker run --rm --user "$(id -u):$(id -g)" -v "$CORPUS:/corpus" "$IMAGE" "$@"; }

section "Build image"
docker build -q -t "$IMAGE" "$CORPUS/build" >/dev/null
pass "image $IMAGE"

section "Render"
rm -rf "$OUT"
mkdir -p "$OUT/extract"
in_corpus python build.py /corpus/src /corpus/out >/dev/null
for f in "${FILES[@]}"; do [[ -s "$OUT/$f" ]] || die "build did not produce $f"; done
pass "${#FILES[@]} files in corpus/out/"

section "Extract (n8n PDF library, Docling without OCR)"
require_env
if [[ -z "$(compose ps -q --status running n8n)" ]] || ! docling_healthy; then
  die "The stack is not running (n8n and a healthy docling are needed). Start it with ./setup.sh, then re-run."
fi
script="$(cat "$CORPUS/build/extract-simple.mjs")"
for f in "${FILES[@]}"; do
  [[ "$f" == *.pdf ]] || continue
  compose exec -T n8n node --input-type=module -e "$script" < "$OUT/$f" > "$OUT/extract/$f.simple.json" \
    || die "simple extraction failed for $f"
  compose exec -T docling curl -sf -X POST http://localhost:5001/v1/convert/file \
    -F "files=@-;filename=$f" -F to_formats=md -F do_ocr=false < "$OUT/$f" > "$OUT/extract/$f.docling.json" \
    || die "Docling conversion failed for $f"
  pass "extracted $f"
done

section "Verify"
in_corpus python verify.py /corpus/out /corpus/golden-set.yaml /corpus/src/ueber-uns.md \
  || die "Verification failed - lab/docs/ left unchanged. Extractions are in corpus/out/extract/."

section "Publish"
for f in "${FILES[@]}"; do cp "$OUT/$f" "$LAB_ROOT/lab/docs/$f"; done
pass "copied ${#FILES[@]} files to lab/docs/"
```

Then make it executable: `chmod +x corpus/build.sh`

- [ ] **Step 4: Syntax check**

Run: `bash -n corpus/build.sh && (command -v shellcheck >/dev/null && shellcheck -x corpus/build.sh || true)`
Expected: no output. Fix any shellcheck findings except SC1091 (sourced file not followed).

- [ ] **Step 5: Commit**

```bash
git add corpus/build/extract-simple.mjs corpus/build.sh
git commit -m "feat(corpus): extraction against the running stack and build.sh"
```

---

### Task 11: End-to-end run, calibration, publish

**Files:**
- Possibly modify: `corpus/style/mcit.css`, `corpus/src/*`, `corpus/build/verify.py` (only per the rule below), spec
- Create (generated): `lab/docs/*.pdf`, `lab/docs/Projekt-Wissensdatenbank.xlsx`
- Modify: `README.md`

- [ ] **Step 1: Run the full build**

Run: `./corpus/build.sh`
Expected: every section passes, verify prints `0 failed`, and 5 files land in `lab/docs/`.

- [ ] **Step 2: If a check fails, calibrate deliberately**

Look at `corpus/out/extract/<file>.simple.json` / `.docling.json` and find out **why**. The rule from spec §6: change the layout or the source so the problem occurs as designed, or, if the extractor really behaves differently from what the spec assumed, update the check **and** the spec (§6 table, or §3.2 "how they show up") in the same commit. Never loosen a check just to make it pass. Typical levers:
- Table A label shares a baseline with a list item: adjust `table.kosten td` padding or vertical alignment in `mcit.css`.
- Docling renders the empty cell differently (for example as `-`): compare the real md and adapt `check_travel_docling` + spec.
- A forced split doesn't land at the end of a line: it always does by construction. If `has_split` fails, inspect the pdfjs item order.

Re-run `./corpus/build.sh` until it is green. Then run the unit tests again: `./run-tests.sh`.

- [ ] **Step 3: Look at the final files**

Open the 4 PDFs (Read tool) and the extraction JSONs. Confirm by eye:
- the boilerplate repeats in #1's simple text;
- table B reads `Deutschland40,00 €` in simple and has an empty cell in Docling;
- #4 shows `Pass-` / `wörter`.

Write down 2–3 striking extraction excerpts. They go into the commit message as evidence and are useful for the lecture.

- [ ] **Step 4: README**

In `README.md`, replace the table row `| Add a document "during the lecture" | \`cp lab/docs-later/<file> lab/docs/\` |` with:
```
| Rebuild the document corpus (only after changing `corpus/`) | `./corpus/build.sh` (needs the running stack) |
```
Then add a short section after the runbook table:
```markdown
## Document corpus

`lab/docs/` holds the five files of the fictional MCIT Consulting GmbH (built from `corpus/`, committed, so the
tower needs no build). Each carries one real-world RAG problem; `corpus/golden-set.yaml` has the evaluation
questions with instructor notes. Details: `docs/superpowers/specs/2026-11-24-document-corpus-design.md`.
```

- [ ] **Step 5: Full test run**

Run: `./run-tests.sh`
Expected: all suites pass (provisioner, labcheck, corpus, shell syntax, host).

- [ ] **Step 6: Commit**

```bash
git add lab/docs README.md corpus docs/superpowers/specs/2026-11-24-document-corpus-design.md
git commit -m "feat(corpus): publish verified MCIT corpus to lab/docs"
```

---

## Spec coverage

| Spec section | Task |
|---|---|
| §2 scenario, fictional domain | 7 (content), 6 |
| §3 five files, names, domains | 6, 7 (`FILES`) |
| §3.1 binding facts | 6, 7 (sources + `test_build`), 9 (checks) |
| §3.2 problems | 9 + 11 (verified on real extractions) |
| §3.3 old version excludable by filename | 7 (`_2023` filename), workflow filter in sub-project 3 |
| §4 golden set | 8 |
| §5 build pipeline, generators, Producer, determinism | 1, 4, 5, 6, 7, 10 |
| §6 verification | 9, 10, 11 |
| §7 parent spec changes | done in the spec commit; README in 11 |
