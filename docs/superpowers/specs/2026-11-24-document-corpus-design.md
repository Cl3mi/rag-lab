# Document Corpus — Design Spec (sub-project 2)

**Date:** 2026-11-24
**Status:** Approved; implemented on branch corpus
**Parent spec:** `2026-11-24-n8n-rag-lab-design.md` (§3 is replaced by this document)

## 1. Purpose

The corpus is the material students index with the pre-built RAG pipeline. Its job is to make
the gap between a textbook RAG system and a (somewhat) production-ready one **visible**. Each file
contains one typical real-world problem that degrades retrieval or answers. In the lab, students:

1. index everything with the naive pipeline,
2. look at what actually landed in the vector DB (chunk inspector, sub-project 3),
3. run the golden-set evaluation (sub-project 3),
4. switch on one simple fix per problem and compare the metrics.

Students identify problems and explain why they matter. They do not engineer solutions:
every fix is a single switch in one node, prepared in advance.

## 2. Scenario

**MCIT Consulting GmbH**: an IT and management consultancy with about 120 employees, headquarters in
Innsbruck, an office in Vienna, founded 2009, clients mainly Austrian SMEs. Its internal knowledge
is scattered across PDFs and one Excel file. Management wants an "internal brain": employees ask
questions in natural language and get answers from the internal knowledge base. The lab builds this
on n8n.

All documents are in **German**. All names, phone numbers, email addresses and domains are fictional
(`mcit-consulting.example`).

## 3. The corpus

Five files in `lab/docs/`, covering four domains. The former `lab/docs-later/` directory has been removed.

| # | File | Domain | Pages / size | Built-in problem | Fix in the pipeline (sub-project 3) |
|---|---|---|---|---|---|
| 1 | `Mitarbeiterhandbuch.pdf` | HR / onboarding | 3 pages | Boilerplate: running header, confidentiality footer and page numbers on every page | Cleaning switch: remove boilerplate |
| 2 | `Reisekosten-Richtlinie_2025.pdf` | Finance / travel | 2–3 pages | The only two tables: **A** has a bullet list inside a cell, **B** has empty cells | Parser switch: `simple` → `docling` |
| 3 | `Reisekosten-Richtlinie_2023.pdf` | (old version of #2) | 2–3 pages | Near-duplicate with outdated values, which compete with #2 at retrieval | Exclude the file (instructor-side, see §3.3) |
| 4 | `IT-Leitfaden.pdf` | IT / tools | 2–3 pages | Made with a different tool: hard line breaks, syllable hyphenation, different running heads | Format-fix switch: join lines, remove hyphenation |
| 5 | `Projekt-Wissensdatenbank.xlsx` | Delivery / lessons learned | 1 sheet, ~14 rows | Text spread over columns, multi-line cells, category only in the first row of each group | Excel mode: `raw` → `row-as-text` |

Shared across all four PDFs: an identical **"Über uns"** paragraph as the first section. It
produces near-identical chunks in every document, which is a further, smaller boilerplate effect.

### 3.1 Content and key facts

The facts below are binding. The golden set (§4) and the verification (§6) depend on them.
The prose around them is free, but each document must read like a realistic internal document.

**"Über uns" (all PDFs, identical):** MCIT Consulting GmbH, founded 2009, headquarters in Innsbruck,
office in Vienna, about 120 employees, IT and management consulting for medium-sized companies.

**#1 Mitarbeiterhandbuch** (Version 4.0, Stand Jänner 2025)
- Header on every page: `MCIT Consulting GmbH · Mitarbeiterhandbuch · INTERN – VERTRAULICH`
- Footer on every page: `Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt. Eine Weitergabe an Dritte ist nur mit schriftlicher Zustimmung der Geschäftsführung zulässig.` plus `Seite X von Y`
- Sections: Über uns, Willkommen bei MCIT, Arbeitszeit, Home-Office, Krankmeldung, Urlaub, Weiterbildung, Ansprechpersonen.
- Facts:
  - Gleitzeit, Kernzeit 9:00–15:00 (Montag bis Donnerstag), Freitag 9:00–12:00.
  - Home-Office: **bis zu 3 Tage pro Woche**, in Abstimmung mit der Teamleitung.
  - Krankmeldung: **bis 9:00 Uhr** an die **Teamleitung** und an **hr@mcit-consulting.example**; ärztliche Bestätigung ab dem 3. Krankheitstag.
  - Urlaub: 25 Arbeitstage pro Jahr.
  - Weiterbildung: arranged individually with the team lead. **No amount and no budget figure anywhere.**

**#2 Reisekosten-Richtlinie_2025** (Version 3.0, Stand Februar 2025)
- Same header and footer style as #1 (title adjusted), so boilerplate occurs here too.
- Running text: purpose, booking rules, approval (trips with expected costs above **500 €** need approval by the team lead), billing deadline (4 weeks).
- **Table A: Erstattungsfähige Kosten.** Columns: Kategorie | Erstattungsfähig | Nachweis.

  | Kategorie | Erstattungsfähig | Nachweis |
  |---|---|---|
  | Fahrtkosten | • Bahn 2. Klasse<br>• Kilometergeld 0,50 €/km<br>• Taxi nur bei Fahrten nach 22:00 Uhr | Beleg |
  | Nebenkosten | • Parkgebühren<br>• Gepäckaufbewahrung<br>• WLAN im Hotel<br>• Visagebühren | Beleg |
  | Übernachtung | • Hotel laut Tabelle B | Rechnung |

- **Table B: Tages- und Nächtigungsgelder.** Some cells are deliberately empty.

  | Land | Tagesgeld | Nächtigungsgeld |
  |---|---|---|
  | Österreich | 30,00 € | 17,00 € |
  | Deutschland | 40,00 € | |
  | Schweiz | 45,00 € | |
  | Italien | 35,00 € | 27,00 € |

- Sentence directly below table B: `Ist kein Nächtigungsgeld angegeben, werden die tatsächlichen Hotelkosten gegen Beleg erstattet (höchstens 150 € pro Nacht).`

**#3 Reisekosten-Richtlinie_2023** (Version 2.1, Stand März 2023)
- Built from the same template as #2, with these values: Kilometergeld **0,42 €/km**; Nebenkosten without "WLAN im Hotel"; Tagesgeld Österreich 26,40 €, **Deutschland 35,00 €**, Schweiz 40,00 €, Italien 32,00 €; Nächtigungsgeld Österreich 15,00 €, Italien 25,00 €; hotel maximum **120 €**; approval threshold **400 €**.
- Nothing in #3 says that it is outdated or replaced. Only the filename year and the "Stand" line give it away.

**#4 IT-Leitfaden** (Stand März 2024), styled as an export from an older wiki system
- Running head on every page: `IT-Leitfaden – Export aus WikiPro 4.2 – 12.03.2024 08:14`. Page numbers are shown as `- 2 -`.
- Sections: Über uns, Wozu dieser Leitfaden?, Passwörter und Anmeldung, VPN und Fernzugriff, Nachrichten und Kalender, Daten und Ablage, Support.
- Facts:
  - Passwörter: **mindestens 14 Zeichen**, Mehrfaktorauthentifizierung ist Pflicht.
  - VPN: nur über den Firmenlaptop.
  - IT-Support during office hours (Mo–Fr 8:00–17:00) via **Ticketportal**. Outside office hours via the **Bereitschaftshotline +43 512 0000 99**.
- Compounds are written without hyphens on purpose ("Mehrfaktorauthentifizierung", "Firmenlaptop",
  "Nachrichten" instead of "E-Mail"): a real compound hyphen at a line end would be indistinguishable from a
  syllable break, and the format fix would wrongly join it.
- Justified text with real syllable hyphenation. The words **Passwörter**, **Bereitschaftshotline** and **Ticketportal** must each be split across a line break at least once (preferred split points marked in the source, see §5; the prose is worded so that each lands at the end of a full line).

**#5 Projekt-Wissensdatenbank.xlsx**: maintained by an employee who prefers Excel to Word
- One sheet `Lessons Learned`. The header is in row 1: `Thema | Problem | Lösung | Ansprechperson | Stand`.
- About 14 rows in 4 groups: Datenmigration, Change Management, Projektkommunikation, Testmanagement.
- `Thema` is filled **only in the first row of each group**, simulating merged cells.
- `Lösung` cells contain 2–4 lines (wrapped text with line breaks inside the cell).
- Key row (group Datenmigration): Problem `Doppelte Kundendaten nach Import aus dem Altsystem`, Lösung containing `Dubletten vor dem Import per Abgleich von UID-Nummer und PLZ bereinigen` and a sign-off by the business department. This row is **not** the first row of its group, so its `Thema` cell is empty.

### 3.2 Problems and how they show up

| Problem | Naive pipeline | With the fix |
|---|---|---|
| Boilerplate (#1, #2, #3) | Header and footer text appears in many chunks, dilutes embeddings, and fills the context with noise | Chunks contain only content |
| Tables (#2, #3) | Simple extraction flattens tables. The header row becomes one line `Kategorie Erstattungsfähig Nachweis`. In table A, "Nebenkosten" stands on its own line, each list item follows on a separate line, then `Beleg`; the CSS bullets are dumped as separate `•` lines further down the page. In table B, empty cells leave no trace (`Deutschland 40,00 €`, next line `Schweiz 45,00 €`), and nothing tells which column a value belongs to | Docling returns Markdown tables with intact rows and empty cells |
| Old version (#3) | Travel questions retrieve 2023 values alongside, or instead of, 2025 values | Only current values are retrieved |
| Different generator (#4) | Words are split ("Pass-" / "wörter"), and every line ends with a hard break. The chunk inspector shows broken text, and keyword-like matching suffers | The format fix rejoins lines and words |
| Excel structure (#5) | Rows are serialised in a way that loses column names and the group context. The key row has no "Datenmigration" | One chunk per row, as `Thema: … / Problem: … / Lösung: …`, with the category forward-filled |

**Docling fixes more than tables.** Docling also drops page furniture (running header, footer,
page numbers, the WikiPro running head of #4) and rejoins syllable hyphenation and hard line breaks.
So switching the parser to `docling` also removes the boilerplate and most of the format problem.
Sub-project 3 must design the switches with that in mind: show each fix in isolation on the
`simple` parser first (naive → cleaning, naive → format fix, …) and present `docling` as "a better
parser fixes several problems at once". Docling artefacts sub-project 3 must expect: `&` is escaped
as `&amp;` in the Markdown, and table cells that contained a CSS bullet list end with stray bullet
glyphs (`… Visagebühren · · · ·`).

How strongly each problem moves the metrics is measured in sub-project 3. The corpus guarantees
that each problem **occurs** (verification, §6), not by how much it changes a metric.

### 3.3 Excluding the old version

Students get no hint about #3. The instructor (or a later step in the lab) can exclude it easily:
the filename carries the year (`_2023`), so a single filename filter in the "Read files" node of the
index workflow drops it. The node and its filter field are part of sub-project 3.

## 4. Golden set

`corpus/golden-set.yaml` is the single source of truth for the evaluation questions. Sub-project 3
puts it into the evaluation workflow, visible to students.

Entry format:

```yaml
- id: q03
  question: "Wie hoch ist das Tagesgeld für Deutschland?"
  source_file: Reisekosten-Richtlinie_2025.pdf      # null for unanswerable questions
  expected_keywords: ["40"]                          # all must appear in a correct answer
  answer_marker: "Deutschland"                       # snippet that identifies the answer chunk
  problem: tables, old-version
  naive_behaviour: "Mixes 35 € (2023) and 40 €; flattened table hides the columns"   # instructor only
  fixed_behaviour: "40 €"                                                  # instructor only
```

The 9 questions:

| id | Question | Source | Expected keywords | Problem |
|---|---|---|---|---|
| q01 | Wie viele Home-Office-Tage pro Woche sind erlaubt? | #1 | `3` | boilerplate |
| q02 | Bis wann muss ich mich krankmelden und bei wem? | #1 | `9:00`, `Teamleitung` | boilerplate |
| q03 | Wie hoch ist das Tagesgeld für Deutschland? | #2 | `40` | tables, old version |
| q04 | Welche Nebenkosten sind erstattungsfähig? | #2 | `Parkgebühren`, `WLAN` | tables (list in cell), old version |
| q05 | Gibt es eine Übernachtungspauschale für die Schweiz? | #2 | `Beleg`, `150` | tables (empty cell), old version |
| q06 | Wie lang muss ein Passwort mindestens sein? | #4 | `14` | format |
| q07 | Wie erreiche ich den IT-Support außerhalb der Bürozeiten? | #4 | `Bereitschaftshotline` | format |
| q08 | Wie wurde das Problem mit doppelten Kundendaten bei der Datenmigration gelöst? | #5 | `UID`, `PLZ` | Excel structure |
| q09 | Wie hoch ist das jährliche Weiterbildungsbudget? | none | none: a correct answer says it is not in the documents | unanswerable |

Keyword matching is case-insensitive and ignores whitespace and hyphenation differences.

## 5. Build pipeline

Everything that produces the corpus lives in `corpus/`. The generated files are **committed** to
`lab/docs/`, so the tower never needs to build anything.

```
corpus/
  src/
    ueber-uns.md                      shared paragraph, included by every PDF
    01-mitarbeiterhandbuch.md
    02-reisekosten.md.j2              Jinja2 template for #2 and #3
    02-reisekosten.versions.yaml      values for 2025 and 2023
    04-it-leitfaden.md                plain headings and paragraphs; ~ marks preferred hyphenation points
    05-wissensdatenbank.yaml          rows of the Excel sheet
  style/
    mcit.css                          header, footer, page numbers, tables (WeasyPrint)
  golden-set.yaml
  build/
    Dockerfile                        Python + WeasyPrint + reportlab + pyphen + openpyxl + Jinja2 + markdown
    build.py                          renders all 5 files into corpus/out/
    render_weasy.py                   Markdown → HTML → PDF with WeasyPrint (#1–#3)
    render_legacy.py                  reportlab renderer for #4 (running head, "- n -" page numbers, producer)
    legacy_layout.py                  greedy justified line breaking with pyphen and "~" split points (#4)
    render_workbook.py                openpyxl writer for #5
    extract-simple.mjs                runs inside the n8n container: n8n's pdfjs + the node's line joining
    verify.py                         the checks in §6
    format_fix.py                     reference format fix (Python twin of the n8n Code node)
    tests/                            pytest for build helpers and format_fix
  build.sh                            build image → render → verify → copy to lab/docs/
```

- **#1, #2, #3:** Markdown → HTML → PDF with **WeasyPrint**, using `mcit.css` for page header and
  footer (CSS paged media). CSS hyphenation is **off** (`hyphens: none`), so these PDFs contain no
  hyphenation artefacts.
- **#4:** rendered with **reportlab** as a different producer: justified lines, hyphenation through
  pyphen, one text line per drawn line, and its own running head and page-number style. A `~` in the
  source (`Pass~wörter`) marks a preferred split point. It is honoured only where it lands naturally:
  the whole word does not fit on the current line, `Pass-` does, and that line is at least 75 % full
  (so it is justified like any other hyphenated line). Otherwise the `~` is ignored and the word is laid
  out normally. The prose is worded so that each key word lands at a line end; `verify.py` checks it.
  (Earlier, a `~` always ended the line, which produced short ragged lines that looked staged and that
  Docling read as paragraph ends, `Pass-\n\nwörter`, which the format fix cannot repair.)
  The PDF metadata `Producer` is set to `WikiPro 4.2 PDF Export`.
- **#5:** generated with **openpyxl**. Lösung cells use wrap text and contain line breaks. Column
  widths are realistic, and only the first row of each group has a `Thema` value.
- Output is deterministic apart from PDF timestamps, which are fixed, so rebuilding without source
  changes produces no meaningful diff.

`corpus/build.sh` steps:
1. Check that `.env` exists and the stack is up (n8n running, docling healthy). If not, stop at once
   with a clear message that says how to start it.
2. Build the corpus image (tagged `rag-lab-corpus`).
3. Render into `corpus/out/` (the container runs as the invoking user).
4. Extract every PDF with both paths (below) into `corpus/out/extract/`, then run `verify.py` (§6).
5. Only if verification passes: copy the 5 files into a temp dir inside `lab/`, then `mv` each into
   `lab/docs/`, so a failed copy never leaves a half-updated set.

## 6. Verification (`verify.py`)

Every check prints PASS or FAIL with a one-line reason. Any FAIL makes `build.sh` exit non-zero and
leaves `lab/docs/` unchanged.

Two extraction paths are used, matching what the lab pipeline will do:
- **simple:** the PDF library inside the n8n image (the one used by the "Extract from File" node),
  executed with `docker compose exec n8n node …`.
- **docling:** a request to the running Docling Serve (`do_ocr=false`, Markdown output) from a
  container on the compose network.

| File | Check |
|---|---|
| #1 | The simple extraction contains the header string at least once per page and the footer disclaimer at least once per page. |
| #2 | Simple: the line containing "Nebenkosten" contains none of the list items (the list is separated from its row), and after whitespace normalisation the text reads `Deutschland 40,00 € Schweiz`, i.e. nothing marks the empty cell. Docling: a Markdown table row contains "Nebenkosten" together with "Parkgebühren" and "WLAN", and the "Deutschland" row has exactly one empty cell after "40,00 €". |
| #3 | Contains `35,00 €` in the Deutschland row and `120 €`; does not contain `WLAN`; contains no word like "veraltet" or "ersetzt". |
| #4 | The simple extraction contains `Pass-` followed by a line break and `wörter`, and the same for `Bereitschafts-`/`hotline` and `Ticket-`/`portal` (any split position). After `format_fix.py`, the whole words `Passwörter`, `Bereitschaftshotline` and `Ticketportal` are present. `Producer` is `WikiPro 4.2 PDF Export`. |
| #4 | Docling: the Markdown contains no split of the three words across a paragraph break (`Pass-` + blank line + `wörter`, any split position), and `format_fix.py` applied to it contains all three words. |
| All | Every extraction file exists and is valid JSON, every Docling response has `status: success`, and the workbook exists. Otherwise each broken input is reported as a FAIL naming the file, and no other check runs. |
| #1–#3 | The simple extraction has no hyphen-plus-line-break artefacts (lowercase letter, `-`, line break, lowercase letter; breaks after real compound hyphens like "E-\nMail" don't count). |
| #5 | Exactly one sheet named `Lessons Learned`; the header matches; the `Thema` column is empty in all rows except the first of each group; at least 3 `Lösung` cells contain a line break; the key row has an empty `Thema`. |
| All PDFs | The "Über uns" paragraph appears verbatim in each (compared with all whitespace removed; for #4 after the format fix). |
| Golden set | For each question with a source: every expected keyword and the answer marker occur in that file's "fixed" extraction: Docling for #1–#3, the format-fixed simple extraction for #4, the cell text for #5. For q09: "Weiterbildungsbudget" occurs in no file, and #1's Weiterbildung section contains no € amount. |

Note on n8n's simple extraction (verified in n8n 2.48.8, `parseText` in n8n-nodes-base): text items on
the same baseline are joined **without** a separator, and a change of baseline starts a new line.
pdfjs itself, however, inserts a synthetic `" "` item where there is a visible gap between two items
on one baseline (observed on the first build: `"Deutschland"`, `" "`, `"40,00 €"`, all at y = 312.75).
So a table row like `Deutschland | 40,00 € | (empty)` comes out as `Deutschland 40,00 €`: a single
space, and nothing marks the empty cell.
The checks compare with whitespace removed where that matters.

The simple-extraction checks for #2 encode how we expect n8n's PDF library to behave. If one fails
on the first build, the layout or the check is adjusted deliberately (and this spec updated); the
check is never just loosened to pass.

`format_fix.py` is the reference for the n8n Code node in sub-project 3: remove a hyphen at a line
end and join with the next line, then replace single line breaks inside paragraphs with spaces. It
has its own unit tests.

## 7. Changes to the parent spec

- §3 "Document corpus" is replaced by a short summary and a reference to this spec.
- §1 learning goals: the five organisational modules give way to the five problem types in §3.2.
  The guiding idea stays the same ("RAG is easy in theory, hard on real document bases").
- §4 (RAG workflows) and §5 (testing) are updated in sub-project 3. Inputs already fixed by this
  spec: the chunk inspector (an HTML page via webhook, per document and per chunk), the golden-set
  evaluation workflow with four metrics (hit rate@k, answer correctness via keywords, faithfulness via
  an LLM judge, context noise as the boilerplate share), the four fix switches, and the filename
  filter for #3.
- Sub-project 3: Docling also drops page furniture (header, footer, page numbers, running heads) and
  rejoins hyphenation, so the `docling` parser switch also fixes the boilerplate and most of the
  format problem. Design the switches with that in mind: compare naive → each fix in isolation on the
  `simple` parser, and present `docling` as "a better parser fixes several problems at once". Expect
  Docling artefacts: `&amp;` escaping and trailing ` · · ·` bullet glyphs in table cells (§3.2).

## 8. Out of scope

- Scanned pages and OCR (Docling runs with `do_ocr=false`).
- Graphics that carry information.
- Access rights.
- Building or changing the n8n workflows (sub-project 3).
