# RAG Workflows Implementation Plan (sub-project 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every lab account gets five n8n workflows (index, chat, chunk inspector, evaluate, results) that start naive, have switch-on fixes, and are verified end to end by `check.sh --rag`.

**Architecture:** Workflow templates are JSON files in `workflows/`, rendered per account by the existing provisioner. All Code-node logic lives in `workflows/code/*.js`, which is inlined at render time (`__CODE_<NAME>__`) and unit-tested with Node through a harness that runs the file exactly like n8n's Code node. The provisioner gains Data Table, publish and run support. A REST driver (`provisioner/lab/rag.py`) switches fixes and runs index + evaluate for the integration check.

**Tech Stack:** n8n 2.48.8 CE (internal REST API), Python 3.12 + httpx + pytest (provisioner), Node 22 `node:test` (Code-node JS), Qdrant REST, LiteLLM (OpenAI-compatible), Docling Serve.

**Spec:** `docs/superpowers/specs/2026-11-24-rag-workflows-design.md`. Read it before starting any task.

---

## Conventions for every task

- Branch: `rag-workflows` (already exists, spec committed). Commit after every task. End each commit message with a blank line and `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Never commit `.env` or `state/`. Never run `docker compose down -v`. Never touch Docker volumes or images that are not this project's (`web-rag-lab_pgdata` is unrelated).
- The dev stack is running (`LAB_MODE=dev`). Helpers come from `scripts/lib.sh`: `source scripts/lib.sh` gives `compose …` and `lab …` (runs `python -m lab` in the provisioner container).
- English for node names, sticky notes and code comments; German for prompts and anything the LLM sees.
- Run all suites with `./run-tests.sh` before committing.

## File structure

| Path | Responsibility |
|---|---|
| `corpus/build/format_fix.py` | Python reference format fix (adds the Markdown-structure rule) |
| `corpus/build/extract-sheet.mjs` | New: XLSX → rows JSON, exactly like n8n's Extract from File |
| `corpus/build.sh` | Also exports test fixtures to `workflows/tests/fixtures/` |
| `workflows/code/*.js` | Code-node bodies (one file per Code node); `// @include x.js` inlines a shared file |
| `workflows/code/boilerplate.js` | Shared: known corpus page furniture + helpers (inspector, noise metric) |
| `workflows/tests/harness.mjs` | Runs a code file like n8n's Code node (`$input`, `$`) |
| `workflows/tests/*.test.mjs` | Node tests for the code files |
| `workflows/tests/fixtures/` | Committed real extractions of `lab/docs/` (simple, Docling, sheet rows, Python format-fix output) |
| `workflows/01-index.json` … `05-results.json` | Workflow templates |
| `provisioner/lab/templates.py` | Adds `load_code`, `load_golden_set` |
| `provisioner/lab/n8n.py` | Adds data tables, get/update/activate/run workflow, executions |
| `provisioner/lab/flatted.py` | Parser for n8n's "flatted" execution data |
| `provisioner/lab/provision.py` | New provisioning order, Data Table, publishing pages, wipe of tables |
| `provisioner/lab/accounts.py` | `CHECK_ACCOUNT = "ragcheck"` |
| `provisioner/lab/rag.py` | REST driver: switch fixes, run workflows, read runs |
| `provisioner/lab/checks.py` | `run_rag_check` + WARN results |
| `provisioner/lab/__main__.py` | `check --rag`, `rag <state>`, `reset ragcheck` |

---

## Milestone A: logic, tested without n8n

### Task 1: Markdown-aware format fix (Python reference)

**Files:**
- Modify: `corpus/build/format_fix.py`
- Test: `corpus/build/tests/test_format_fix.py`

The fix becomes line-based so the JS twin (Task 4) can match it exactly. A line break is joined into a space only if both neighbouring lines are non-blank and neither is Markdown structure.

- [ ] **Step 1: Add failing tests** (append to `corpus/build/tests/test_format_fix.py`)

```python
def test_keeps_markdown_table_rows():
    md = "| Land | Tagesgeld |\n|---|---|\n| Deutschland | 40,00 € |"
    assert fix_format(md) == md


def test_keeps_list_items_and_headings():
    md = "## Passwörter\n- erstes\n- zweites\n1. Schritt\n* Stern"
    assert fix_format(md) == md


def test_joins_paragraph_after_a_heading_but_not_into_it():
    assert fix_format("## Titel\nerste Zeile\nzweite Zeile") == "## Titel\nerste Zeile zweite Zeile"


def test_blank_lines_with_spaces_stay_breaks():
    assert fix_format("eins\n  \nzwei") == "eins\n  \nzwei"
```

- [ ] **Step 2: Run, expect the table/list tests to FAIL**

Run: `docker build -q -t rag-lab-corpus corpus/build >/dev/null && docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_format_fix.py`
Expected: FAIL in `test_keeps_markdown_table_rows`, `test_keeps_list_items_and_headings`.

- [ ] **Step 3: Replace the implementation** (`corpus/build/format_fix.py`, keep the module docstring, update its second paragraph)

```python
"""Reference format fix for PDFs with hard line breaks and syllable hyphenation.

The n8n Code node (workflows/code/format-fix.js) does exactly this; keep the two in sync.
Lines that are Markdown structure (table rows, list items, headings) keep their line breaks,
so the fix is also safe on Docling output.
"""
import re

_HYPHENATED = re.compile(r"([a-zäöüß])-[ \t]*\n[ \t]*([a-zäöüß])")
_STRUCTURE = re.compile(r"^[ \t]*(\||#|[-*] |\d+\. )")


def _joinable(line: str) -> bool:
    return line.strip(" \t") != "" and not _STRUCTURE.match(line)


def fix_format(text: str) -> str:
    """Rejoin words split at a line end, then turn single line breaks inside paragraphs into spaces."""
    text = _HYPHENATED.sub(r"\1\2", text)
    lines = text.split("\n")
    out = lines[0]
    for prev, line in zip(lines, lines[1:]):
        if _joinable(prev) and _joinable(line):
            out = out.rstrip(" \t") + " " + line.lstrip(" \t")
        else:
            out += "\n" + line
    return out
```

- [ ] **Step 4: Run the whole corpus suite, expect PASS**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q`
Expected: all pass (55 + 4).

- [ ] **Step 5: Re-verify the corpus against the live stack** (verify.py uses `fix_format`)

Run: `./corpus/build.sh`
Expected: all checks PASS, `lab/docs/` unchanged (`git status --short lab/docs` prints nothing).

- [ ] **Step 6: Commit** — `feat(corpus): format fix keeps Markdown structure`

---

### Task 2: Export real extractions as test fixtures

**Files:**
- Create: `corpus/build/extract-sheet.mjs`
- Modify: `corpus/build.sh`
- Create (generated, committed): `workflows/tests/fixtures/*`

n8n's Extract from File (XLSX) calls SheetJS `sheet_to_json(sheet, {})` with default options: the first row is the header, **empty cells are omitted** from the row object (verified in `n8n-nodes-base/dist/nodes/SpreadsheetFile/v2/fromFile.operation.js`). PDF text = pages joined with `\n\n` (`utils/binary.js`).

- [ ] **Step 1: Create `corpus/build/extract-sheet.mjs`**

```js
// Runs inside the n8n container: XLSX on stdin -> rows JSON on stdout, exactly as
// n8n's "Extract from File" (XLSX) produces them: sheet_to_json with default options
// (first row = header, empty cells omitted).
import { createRequire } from "node:module";
import { realpathSync } from "node:fs";

const base = realpathSync("/usr/local/lib/node_modules/n8n/node_modules/n8n-nodes-base");
const req = createRequire(`${base}/package.json`);
const XLSX = req("@e965/xlsx");

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const workbook = XLSX.read(Buffer.concat(chunks), { type: "buffer" });
const sheet = workbook.Sheets[workbook.SheetNames[0]];
process.stdout.write(JSON.stringify(XLSX.utils.sheet_to_json(sheet, {})));
```

- [ ] **Step 2: Extend `corpus/build.sh`** — after the publish step, add a fixture export section (reuse existing variables `$OUT`, `$CORPUS`; read the file first and follow its `section`/`pass`/`die` style):

```bash
section "Workflow test fixtures"
FIX="$LAB_ROOT/workflows/tests/fixtures"
mkdir -p "$FIX"
compose exec -T n8n node --input-type=module -e "$(cat "$CORPUS/build/extract-sheet.mjs")" \
  < "$OUT/Projekt-Wissensdatenbank.xlsx" > "$FIX/Projekt-Wissensdatenbank.rows.json" \
  || die "sheet extraction failed"
docker run --rm --user "$(id -u):$(id -g)" -v "$CORPUS:/corpus" -v "$FIX:/fixtures" rag-lab-corpus \
  python export_fixtures.py /corpus/out/extract /fixtures || die "fixture export failed"
pass "fixtures in workflows/tests/fixtures/"
```

- [ ] **Step 3: Create `corpus/build/export_fixtures.py`**

```python
"""Writes the extractions the n8n Code nodes are tested against (workflows/tests/fixtures/).

<pdf>.simple.txt     pages joined with a blank line, as n8n's Extract from File does
<pdf>.docling.md     Docling's Markdown
<pdf>.formatfix.txt  fix_format(<pdf>.simple.txt): the JS format fix must match it byte for byte
"""
import json
import sys
from pathlib import Path

from format_fix import fix_format


def main(extract_dir: str, fixtures_dir: str) -> None:
    src, dst = Path(extract_dir), Path(fixtures_dir)
    for simple in sorted(src.glob("*.pdf.simple.json")):
        pdf = simple.name.removesuffix(".simple.json")
        text = "\n\n".join(json.loads(simple.read_text())["pages"])
        (dst / f"{pdf}.simple.txt").write_text(text, encoding="utf-8")
        (dst / f"{pdf}.formatfix.txt").write_text(fix_format(text), encoding="utf-8")
        docling = json.loads((src / f"{pdf}.docling.json").read_text())
        (dst / f"{pdf}.docling.md").write_text(docling["document"]["md_content"], encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
```

- [ ] **Step 4: Run** `./corpus/build.sh`
Expected: PASS lines incl. "fixtures in workflows/tests/fixtures/"; `ls workflows/tests/fixtures` shows 4 × 3 PDF files + `Projekt-Wissensdatenbank.rows.json`. Check: `python3 -c "import json;r=json.load(open('workflows/tests/fixtures/Projekt-Wissensdatenbank.rows.json'));print(len(r), sum('Thema' in x for x in r))"` prints `14 4`.

- [ ] **Step 5: Commit** — `feat(corpus): export real extractions as workflow test fixtures`

---

### Task 3: Node harness for Code-node files + test suite in run-tests.sh

**Files:**
- Create: `workflows/tests/harness.mjs`, `workflows/tests/harness.test.mjs`, `workflows/code/.gitkeep`
- Modify: `run-tests.sh`

n8n runs a Code node ("Run once for all items") as an async function body with `$input` and `$` in scope, and expects an array of `{json, binary?}` back. The harness does the same, and resolves `// @include <file>` lines the same way the provisioner will (Task 9).

- [ ] **Step 1: Create `workflows/tests/harness.mjs`**

```js
// Runs a workflows/code/*.js file the way n8n's Code node ("Run once for all items") does.
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const CODE_DIR = path.join(HERE, "..", "code");
export const FIXTURES = path.join(HERE, "fixtures");

// Same rule as provisioner/lab/templates.py: a line "// @include x.js" is replaced by that file.
export function loadCode(name) {
  const source = readFileSync(path.join(CODE_DIR, name), "utf8");
  return source.replace(/^\/\/ @include (\S+)$/gm, (_, file) => loadCode(file));
}

export function fixture(name) {
  return readFileSync(path.join(FIXTURES, name), "utf8");
}

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const asItems = (list) => list.map((x) => (x && "json" in x ? x : { json: x }));

// items: input items (plain objects or {json, binary}); nodes: {"Node name": [items]} for $("Node name").
export async function runCode(name, items, nodes = {}) {
  const input = asItems(items);
  const $input = { all: () => input, first: () => input[0] };
  const $ = (node) => {
    if (!(node in nodes)) throw new Error(`test did not provide node "${node}"`);
    const list = asItems(nodes[node]);
    return { all: () => list, first: () => list[0] };
  };
  const result = await new AsyncFunction("$input", "$", loadCode(name))($input, $);
  return result.map((item) => item.json);
}
```

- [ ] **Step 2: Create `workflows/tests/harness.test.mjs`**

```js
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import path from "node:path";
import { CODE_DIR, loadCode, runCode } from "./harness.mjs";

test("includes are resolved and code runs with $input and $", async () => {
  mkdirSync(CODE_DIR, { recursive: true });
  const a = path.join(CODE_DIR, "zz-test-a.js"), b = path.join(CODE_DIR, "zz-test-b.js");
  writeFileSync(b, "const TWO = 2;");
  writeFileSync(a, "// @include zz-test-b.js\nreturn $input.all().map(i => ({ json: { v: i.json.v * TWO, n: $('Other').first().json.n } }));");
  try {
    assert.match(loadCode("zz-test-a.js"), /const TWO = 2;/);
    assert.deepEqual(await runCode("zz-test-a.js", [{ v: 1 }, { v: 3 }], { Other: [{ n: "x" }] }),
      [{ v: 2, n: "x" }, { v: 6, n: "x" }]);
  } finally {
    rmSync(a); rmSync(b);
  }
});
```

- [ ] **Step 3: Add the suite to `run-tests.sh`** after the corpus suite:

```bash
echo "== workflow code =="
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/workflows:/workflows" -w /workflows node:22.12.0-alpine \
  node --test tests/
```

(`node --test tests/` runs every `*.test.mjs` in the directory on Node 22.)

- [ ] **Step 4: Run** `./run-tests.sh` — expected: new section prints `pass 1`, everything else unchanged.
- [ ] **Step 5: Commit** — `test(workflows): node harness for Code-node files`

---

### Task 4: Code — Format fix and Remove boilerplate

**Files:**
- Create: `workflows/code/format-fix.js`, `workflows/code/remove-boilerplate.js`
- Test: `workflows/tests/index-text.test.mjs`

Items reaching these nodes look like `{text, source, type: "pdf"}` (produced by Pick text, Task 5).

- [ ] **Step 1: Write the failing tests** — `workflows/tests/index-text.test.mjs`

```js
import { test } from "node:test";
import assert from "node:assert/strict";
import { fixture, runCode } from "./harness.mjs";

const PDFS = ["Mitarbeiterhandbuch.pdf", "Reisekosten-Richtlinie_2025.pdf", "Reisekosten-Richtlinie_2023.pdf", "IT-Leitfaden.pdf"];
const item = (text, source = "x.pdf") => ({ text, source, type: "pdf" });

test("format fix matches the Python reference on every real extraction", async () => {
  for (const pdf of PDFS) {
    const [out] = await runCode("format-fix.js", [item(fixture(`${pdf}.simple.txt`), pdf)]);
    assert.equal(out.text, fixture(`${pdf}.formatfix.txt`), pdf);
    assert.equal(out.source, pdf);
  }
});

test("format fix leaves Docling tables intact", async () => {
  const md = fixture("Reisekosten-Richtlinie_2025.pdf.docling.md");
  const [out] = await runCode("format-fix.js", [item(md)]);
  const rows = (s) => s.split("\n").filter((l) => l.startsWith("|"));
  assert.deepEqual(rows(out.text), rows(md));
});

test("remove boilerplate drops repeated page furniture and page numbers, keeps answers", async () => {
  const checks = {
    "Mitarbeiterhandbuch.pdf": ["bis zu 3 Tage pro Woche", "bis 9:00 Uhr"],
    "IT-Leitfaden.pdf": ["Bereitschaftshotline", "Ticketportal"],
    "Reisekosten-Richtlinie_2025.pdf": ["Deutschland", "Gepäckaufbewahrung"],
  };
  for (const [pdf, keep] of Object.entries(checks)) {
    const [out] = await runCode("remove-boilerplate.js", [item(fixture(`${pdf}.simple.txt`), pdf)]);
    assert.doesNotMatch(out.text, /INTERN – VERTRAULICH|Seite \d+ von \d+|Export aus WikiPro|^- \d+ -$|ausschließlich für den internen Gebrauch/m, pdf);
    for (const k of keep) assert.ok(out.text.includes(k), `${pdf} lost "${k}"`);
  }
});

test("remove boilerplate keeps short repeated lines (table cells)", async () => {
  const text = "30 €\nEin langer einmaliger Satz im Fließtext.\n30 €";
  const [out] = await runCode("remove-boilerplate.js", [item(text)]);
  assert.equal(out.text, text);
});
```

- [ ] **Step 2: Run** `docker run --rm -v "$PWD/workflows:/workflows" -w /workflows node:22.12.0-alpine node --test tests/` — expected: FAIL (files missing).

- [ ] **Step 3: Create `workflows/code/format-fix.js`**

```js
// Format fix: some PDF generators break lines inside paragraphs and split words with a hyphen
// ("Pass-" / "wörter"). Rejoin those words, then join the lines of a paragraph with spaces.
// Markdown structure (table rows, list items, headings) keeps its line breaks.
// Keep in sync with corpus/build/format_fix.py.
const HYPHENATED = /([a-zäöüß])-[ \t]*\n[ \t]*([a-zäöüß])/g;
const STRUCTURE = /^[ \t]*(\||#|[-*] |\d+\. )/;
const joinable = (line) => line.trim() !== "" && !STRUCTURE.test(line);

function fixFormat(text) {
  const lines = text.replace(HYPHENATED, "$1$2").split("\n");
  let out = lines[0];
  for (let i = 1; i < lines.length; i++) {
    if (joinable(lines[i - 1]) && joinable(lines[i])) out = out.replace(/[ \t]+$/, "") + " " + lines[i].replace(/^[ \t]+/, "");
    else out += "\n" + lines[i];
  }
  return out;
}

return $input.all().map((item) => ({ json: { ...item.json, text: fixFormat(item.json.text) } }));
```

Note: JS `String.prototype.trim()` also strips other whitespace than space/tab; Python `_joinable` uses `strip(" \t")`. If the parity test fails on a fixture, change JS to `line.replace(/^[ \t]+|[ \t]+$/g, "") !== ""`.

- [ ] **Step 4: Create `workflows/code/remove-boilerplate.js`**

```js
// Remove boilerplate: headers, footers and running heads repeat on every page and end up in
// the chunks. Generic rule, nothing document-specific: within one document, a line of at least
// MIN_LENGTH characters that occurs MIN_REPEATS times or more is page furniture, and so are
// page-number lines. Runs before the format fix, which would merge these lines into the text.
const MIN_REPEATS = 2;   // the shortest document has 2 pages
const MIN_LENGTH = 20;   // short lines such as "30 €" legitimately repeat in tables
const PAGE_NUMBER = /^\s*(Seite\s+\d+\s+von\s+\d+|-\s*\d+\s*-)\s*$/i;

function removeBoilerplate(text) {
  const lines = text.split("\n");
  const counts = new Map();
  for (const line of lines) {
    const key = line.trim();
    if (key.length >= MIN_LENGTH) counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const isBoilerplate = (line) => PAGE_NUMBER.test(line) || (counts.get(line.trim()) ?? 0) >= MIN_REPEATS;
  return lines.filter((line) => !isBoilerplate(line)).join("\n").replace(/\n{3,}/g, "\n\n");
}

return $input.all().map((item) => ({ json: { ...item.json, text: removeBoilerplate(item.json.text) } }));
```

- [ ] **Step 5: Run the node tests** — expected: PASS. If "keeps answers" fails, look at which line was removed (print the removed lines) and adjust `MIN_LENGTH` — do not add document-specific strings.
- [ ] **Step 6: Commit** — `feat(workflows): format fix and boilerplate removal code`

---

### Task 5: Code — Pick text, Rows as records, Sheet to text

**Files:**
- Create: `workflows/code/pick-text.js`, `workflows/code/rows-as-records.js`, `workflows/code/sheet-to-text.js`
- Modify: `workflows/tests/index-text.test.mjs`

Inputs:
- Pick text receives either Extract from File output (`{text, …}` + `binary.data.fileName`) or the Docling HTTP response (`{document: {filename, md_content}, status}`).
- Rows as records and Sheet to text receive SheetJS rows (`{Thema?, Problem, Lösung, Ansprechperson, Stand}`); the XLSX file name is taken from node "Read files".

- [ ] **Step 1: Append failing tests** to `workflows/tests/index-text.test.mjs`

```js
const ROWS = () => JSON.parse(fixture("Projekt-Wissensdatenbank.rows.json"));
const READ_FILES = { "Read files": [{ json: {}, binary: { data: { fileName: "Projekt-Wissensdatenbank.xlsx" } } },
                                    { json: {}, binary: { data: { fileName: "IT-Leitfaden.pdf" } } }] };

test("pick text takes Docling markdown or the extracted text", async () => {
  const out = await runCode("pick-text.js", [
    { json: { status: "success", document: { filename: "A.pdf", md_content: "# A" } } },
    { json: { text: "plain" }, binary: { data: { fileName: "B.pdf" } } },
  ]);
  assert.deepEqual(out, [{ text: "# A", source: "A.pdf", type: "pdf" }, { text: "plain", source: "B.pdf", type: "pdf" }]);
});

test("rows as records: one record per row, topic filled down", async () => {
  const out = await runCode("rows-as-records.js", ROWS(), READ_FILES);
  assert.equal(out.length, 14);
  for (const r of out) {
    assert.match(r.text, /^Thema: .+\nProblem: /);
    assert.equal(r.source, "Projekt-Wissensdatenbank.xlsx");
    assert.equal(r.record, true);
  }
  const dup = out.find((r) => r.text.includes("Doppelte Kundendaten"));
  assert.match(dup.text, /UID-Nummer und PLZ/);
});

test("sheet to text without records: the whole sheet as one CSV-like text", async () => {
  const out = await runCode("sheet-to-text.js", ROWS(), READ_FILES);
  assert.equal(out.length, 1);
  const lines = out[0].text.split("\n");
  assert.equal(lines[0], "Thema;Problem;Lösung;Ansprechperson;Stand");
  assert.equal(lines.length, 15);
  assert.equal(out[0].source, "Projekt-Wissensdatenbank.xlsx");
  assert.equal(out[0].type, "xlsx");
});

test("sheet to text passes records through", async () => {
  const records = await runCode("rows-as-records.js", ROWS(), READ_FILES);
  const out = await runCode("sheet-to-text.js", records, READ_FILES);
  assert.deepEqual(out, records);
});
```

- [ ] **Step 2: Run node tests** — expected: the 4 new tests FAIL.

- [ ] **Step 3: Create `workflows/code/pick-text.js`**

```js
// Pick text: if "Use Docling" is on, the item is Docling's response (Markdown); otherwise it is
// the plain text from "Extract text". Either way, one item per PDF: {text, source, type}.
return $input.all().map((item) => {
  const doc = item.json.document;
  if (doc && typeof doc.md_content === "string") {
    return { json: { text: doc.md_content, source: doc.filename, type: "pdf" } };
  }
  return { json: { text: item.json.text, source: item.binary?.data?.fileName, type: "pdf" } };
});
```

- [ ] **Step 4: Create `workflows/code/rows-as-records.js`**

```js
// Rows as records: every row becomes one self-contained text ("Thema: … / Problem: … / …").
// The sheet only fills "Thema" in the first row of each group, so it is filled down first.
const source = $("Read files").all().map((i) => i.binary?.data?.fileName).find((n) => /\.xlsx$/i.test(n ?? ""));
const columns = [];
for (const { json } of $input.all()) for (const key of Object.keys(json)) if (!columns.includes(key)) columns.push(key);

let topic = "";
return $input.all().map(({ json: row }) => {
  topic = row.Thema || topic;
  const filled = { ...row, Thema: topic };
  const text = columns.filter((c) => filled[c] !== undefined && filled[c] !== "").map((c) => `${c}: ${filled[c]}`).join("\n");
  return { json: { text, source, type: "xlsx", record: true } };
});
```

Column order: SheetJS gives keys in sheet column order for rows that have all cells; the first row has `Thema`, so `columns` starts with `Thema`. The test asserts `^Thema: .+\nProblem: `.

- [ ] **Step 5: Create `workflows/code/sheet-to-text.js`**

```js
// Sheet to text: what a generic loader does with a spreadsheet — the whole sheet becomes one
// text, one line per row, which the splitter later cuts anywhere. If "Rows as records" is on,
// the rows are already self-contained texts and pass through unchanged.
const items = $input.all();
if (items.every((i) => i.json.record === true)) return items;

const source = $("Read files").all().map((i) => i.binary?.data?.fileName).find((n) => /\.xlsx$/i.test(n ?? ""));
const columns = [];
for (const { json } of items) for (const key of Object.keys(json)) if (!columns.includes(key)) columns.push(key);
const lines = [columns.join(";"), ...items.map(({ json }) => columns.map((c) => json[c] ?? "").join(";"))];
return [{ json: { text: lines.join("\n"), source, type: "xlsx" } }];
```

- [ ] **Step 6: Run node tests** — expected: PASS.
- [ ] **Step 7: Commit** — `feat(workflows): pick text, rows as records, sheet to text code`

---

### Task 6: Code — boilerplate patterns, retrieval helpers, chunk inspector page

**Files:**
- Create: `workflows/code/boilerplate.js`, `workflows/code/chunks-page.js`, `workflows/code/retrieved-chunks.js`
- Test: `workflows/tests/pages.test.mjs`

`boilerplate.js` is the one fixed list of known corpus furniture (spec §7.2). It is only ever `@include`d. It must not `return`.

Qdrant scroll response item (HTTP node, "Never error" on, full response off): `{result: {points: [{id, payload: {content, metadata: {source, type, loc?}}}]}}` or, if the collection does not exist, `{status: {error: "Not found: …"}}`.
Qdrant search response item: `{result: [{id, score, payload: {content, metadata}}]}`.

- [ ] **Step 1: Write failing tests** — `workflows/tests/pages.test.mjs`

```js
import { test } from "node:test";
import assert from "node:assert/strict";
import { fixture, loadCode, runCode } from "./harness.mjs";

const helpers = new Function(loadCode("boilerplate.js") + "\nreturn { boilerplateRanges, boilerplateChars, markBoilerplate, escapeHtml };")();

test("boilerplate patterns find all known furniture in the simple extractions", () => {
  const hb = fixture("Mitarbeiterhandbuch.pdf.simple.txt");
  const it = fixture("IT-Leitfaden.pdf.simple.txt");
  const covered = (text, phrase) => {
    const at = text.indexOf(phrase);
    return helpers.boilerplateRanges(text).some(([s, e]) => s <= at && at + phrase.length <= e);
  };
  for (const p of ["MCIT Consulting GmbH · Mitarbeiterhandbuch · INTERN – VERTRAULICH", "Seite 1 von 3",
                   "Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt."]) assert.ok(covered(hb, p), p);
  for (const p of ["IT-Leitfaden – Export aus WikiPro 4.2 – 12.03.2024 08:14", "- 1 -"]) assert.ok(covered(it, p), p);
  assert.equal(helpers.boilerplateChars("Home-Office bis zu 3 Tage pro Woche."), 0);
});

test("disclaimer is found even when joined by the format fix or split by chunking", () => {
  const joined = "Text. Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt. Eine Weitergabe an Dritte ist nur mit schriftlicher Zustimmung der Geschäftsführung zulässig. Mehr.";
  assert.ok(helpers.boilerplateChars(joined) > 150);
  assert.ok(helpers.boilerplateChars("Dritte ist nur mit schriftlicher Zustimmung der Geschäftsführung zulässig.") > 50);
});

test("markBoilerplate escapes HTML and wraps furniture in <mark>", () => {
  const html = helpers.markBoilerplate("a < b\nSeite 2 von 3");
  assert.equal(html, "a &lt; b\n<mark>Seite 2 von 3</mark>");
});

test("chunk inspector groups chunks per document and highlights furniture", async () => {
  const points = [
    { id: 1, payload: { content: "Seite 1 von 3\nHome-Office", metadata: { source: "Mitarbeiterhandbuch.pdf", loc: { lines: { from: 1 } } } } },
    { id: 2, payload: { content: "Passwörter <b>", metadata: { source: "IT-Leitfaden.pdf" } } },
  ];
  const [out] = await runCode("chunks-page.js", [{ result: { points } }]);
  assert.match(out.html, /<h2[^>]*>IT-Leitfaden\.pdf/);
  assert.match(out.html, /<mark>Seite 1 von 3<\/mark>/);
  assert.match(out.html, /Passwörter &lt;b&gt;/);
  assert.match(out.html, /2 chunks/);
});

test("chunk inspector empty state", async () => {
  const [out] = await runCode("chunks-page.js", [{ status: { error: "Not found: Collection `x` doesn't exist!" } }]);
  assert.match(out.html, /No chunks yet/);
});

test("retrieved chunks: one item per hit", async () => {
  const out = await runCode("retrieved-chunks.js", [{ result: [
    { id: "a", score: 0.71, payload: { content: "T1", metadata: { source: "A.pdf" } } },
    { id: "b", score: 0.42, payload: { content: "T2", metadata: { source: "B.pdf" } } }] }]);
  assert.deepEqual(out, [{ source: "A.pdf", score: 0.71, text: "T1" }, { source: "B.pdf", score: 0.42, text: "T2" }]);
});
```

- [ ] **Step 2: Run node tests** — expected: new tests FAIL.

- [ ] **Step 3: Create `workflows/code/boilerplate.js`**

```js
// Known page furniture of the MCIT documents (headers, footers, running heads, page numbers).
// Used to highlight boilerplate in the chunk inspector and to measure "context noise" in the
// evaluation. The "Remove boilerplate" fix does NOT use this list, so the metric measures the fix.
const words = (sentence) => sentence.split(" ").map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
const BOILERPLATE = [
  /MCIT Consulting GmbH · [^·\n]+ · INTERN – VERTRAULICH/g,
  new RegExp(words("Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt."), "g"),
  new RegExp(words("Eine Weitergabe an"), "g"),
  new RegExp(words("Dritte ist nur mit schriftlicher Zustimmung der Geschäftsführung zulässig."), "g"),
  /Seite\s+\d+\s+von\s+\d+/g,
  /IT-Leitfaden – Export aus WikiPro 4\.2 – \d{2}\.\d{2}\.\d{4} \d{2}:\d{2}/g,
  /(?<=^|\s)- \d+ -(?=\s|$)/g,
];

function boilerplateRanges(text) {
  const ranges = [];
  for (const pattern of BOILERPLATE) {
    for (const m of text.matchAll(pattern)) ranges.push([m.index, m.index + m[0].length]);
  }
  ranges.sort((a, b) => a[0] - b[0]);
  const merged = [];
  for (const r of ranges) {
    const last = merged[merged.length - 1];
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
    else merged.push([...r]);
  }
  return merged;
}

const boilerplateChars = (text) => boilerplateRanges(text).reduce((n, [s, e]) => n + e - s, 0);

const escapeHtml = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function markBoilerplate(text) {
  let html = "", at = 0;
  for (const [s, e] of boilerplateRanges(text)) {
    html += escapeHtml(text.slice(at, s)) + "<mark>" + escapeHtml(text.slice(s, e)) + "</mark>";
    at = e;
  }
  return html + escapeHtml(text.slice(at));
}
```

Note: "Eine Weitergabe an" alone is generic German; it is matched because in this corpus it only occurs in the disclaimer. Check with `grep -c "Eine Weitergabe an" workflows/tests/fixtures/*.docling.md` → all 0 (Docling drops footers), and in the simple fixtures it only appears in footer lines.

- [ ] **Step 4: Create `workflows/code/chunks-page.js`**

```js
// Chunk inspector: shows what is really stored in the vector database, per document and per
// chunk. Known boilerplate is highlighted, because it ends up in the context of every answer.
// @include boilerplate.js
const response = $input.first().json;
const points = response.result?.points ?? [];
const style = `<style>
body{font-family:system-ui,sans-serif;margin:24px;max-width:1100px;color:#222}
h1{margin:0 0 4px} .meta{color:#666;margin-bottom:24px}
h2{margin:32px 0 8px;font-size:18px} h2 small{color:#666;font-weight:normal}
.chunk{border:1px solid #ccc;border-radius:6px;padding:8px 12px;margin:8px 0;white-space:pre-wrap;font:13px/1.45 ui-monospace,monospace}
.chunk .n{color:#888;font-size:11px;display:block;margin-bottom:4px}
mark{background:#ffd5d5;color:#a00}
</style>`;
const page = (body) => [{ json: { html: `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Chunk inspector</title>${style}</head><body><h1>Chunk inspector</h1>${body}</body></html>` } }];

if (points.length === 0) {
  return page(`<p class="meta">No chunks yet: run <b>01 Index documents</b>, then reload this page.</p>`);
}

const bySource = new Map();
for (const p of points) {
  const source = p.payload?.metadata?.source ?? "(unknown)";
  if (!bySource.has(source)) bySource.set(source, []);
  bySource.get(source).push(p);
}
const line = (p) => p.payload?.metadata?.loc?.lines?.from ?? 0;
let body = `<p class="meta">${points.length} chunks in ${bySource.size} documents · <mark>red</mark> = known boilerplate (header, footer, page numbers) · ${new Date().toLocaleString("de-AT")}</p>`;
for (const source of [...bySource.keys()].sort()) {
  const chunks = bySource.get(source).sort((a, b) => line(a) - line(b));
  const total = chunks.reduce((n, p) => n + (p.payload.content ?? "").length, 0);
  const noise = chunks.reduce((n, p) => n + boilerplateChars(p.payload.content ?? ""), 0);
  body += `<h2>${escapeHtml(source)} <small>${chunks.length} chunks · ${total ? Math.round((100 * noise) / total) : 0} % boilerplate</small></h2>`;
  chunks.forEach((p, i) => {
    body += `<div class="chunk"><span class="n">#${i + 1} · ${(p.payload.content ?? "").length} characters</span>${markBoilerplate(p.payload.content ?? "")}</div>`;
  });
}
return page(body);
```

- [ ] **Step 5: Create `workflows/code/retrieved-chunks.js`**

```js
// Turns Qdrant's search response into one item per retrieved chunk: {source, score, text}.
return ($input.first().json.result ?? []).map((hit) => ({
  json: { source: hit.payload?.metadata?.source ?? "(unknown)", score: hit.score, text: hit.payload?.content ?? "" },
}));
```

- [ ] **Step 6: Run node tests** — expected: PASS.
- [ ] **Step 7: Commit** — `feat(workflows): boilerplate patterns, chunk inspector page, retrieval code`

---

### Task 7: Code — Chat prompt and answer

**Files:**
- Create: `workflows/code/question.js`, `workflows/code/build-prompt.js`, `workflows/code/answer.js`
- Test: `workflows/tests/chat.test.mjs`

Chat data flow (spec §5): Question → Embed question (HTTP) → Search (HTTP) → Retrieved chunks → [Score threshold] (Filter, *Always output data* on, so an empty filter result yields one empty item `{}`) → Build prompt → [Strict prompt] (Set node that overwrites `system_prompt`, keeps other fields) → LLM (HTTP `/v1/chat/completions`, body from `$json`) → Answer (reads the prompt item from node "Build prompt" — always on — and the reply from `$json.choices[0].message.content`).

- [ ] **Step 1: Write failing tests** — `workflows/tests/chat.test.mjs`

```js
import { test } from "node:test";
import assert from "node:assert/strict";
import { runCode } from "./harness.mjs";

test("question accepts the chat trigger and the evaluate call", async () => {
  assert.deepEqual(await runCode("question.js", [{ chatInput: "Wie?", sessionId: "s" }]), [{ question: "Wie?" }]);
  assert.deepEqual(await runCode("question.js", [{ id: "q01", question: "Was?" }]), [{ question: "Was?" }]);
});

test("build prompt numbers the chunks and ignores the empty item of an empty filter", async () => {
  const nodes = { Question: [{ question: "Wie viele Tage?" }] };
  const [p] = await runCode("build-prompt.js", [{ source: "A.pdf", score: 0.8, text: "drei Tage" }, { source: "B.pdf", score: 0.6, text: "x" }], nodes);
  assert.equal(p.question, "Wie viele Tage?");
  assert.equal(p.sources.length, 2);
  assert.match(p.user_prompt, /\[1\] \(A\.pdf\)\ndrei Tage/);
  assert.match(p.user_prompt, /Frage: Wie viele Tage\?/);
  assert.equal(p.system_prompt, "Beantworte die Frage anhand des Kontexts.");
  const [empty] = await runCode("build-prompt.js", [{}], nodes);
  assert.deepEqual(empty.sources, []);
  assert.match(empty.user_prompt, /\(kein Kontext gefunden\)/);
});

test("answer returns chat output plus structured fields", async () => {
  const prompt = { question: "Q", sources: [{ source: "A.pdf", score: 0.8123, text: "x".repeat(400) }] };
  const [out] = await runCode("answer.js", [{ choices: [{ message: { content: "Drei Tage." } }] }], { "Build prompt": [prompt] });
  assert.equal(out.answer, "Drei Tage.");
  assert.deepEqual(out.sources, prompt.sources);
  assert.match(out.output, /^Drei Tage\.\n\n📎 Quellen\n1\. A\.pdf · Score 0\.81 · x{300}…$/);
});
```

- [ ] **Step 2: Run node tests** — expected: FAIL.

- [ ] **Step 3: Create the three files**

`workflows/code/question.js`:
```js
// The question comes either from the chat window (chatInput) or from "04 Evaluate" (question).
return $input.all().map((item) => ({ json: { question: item.json.chatInput ?? item.json.question } }));
```

`workflows/code/build-prompt.js`:
```js
// Builds the prompt from the retrieved chunks. The system prompt here is the naive one;
// "Strict prompt" (off at the start) replaces it.
const question = $("Question").first().json.question;
const sources = $input.all().map((i) => i.json).filter((c) => typeof c.text === "string");
const context = sources.length
  ? sources.map((c, i) => `[${i + 1}] (${c.source})\n${c.text}`).join("\n\n")
  : "(kein Kontext gefunden)";
return [{ json: {
  question,
  sources,
  system_prompt: "Beantworte die Frage anhand des Kontexts.",
  user_prompt: `Kontext:\n${context}\n\nFrage: ${question}`,
} }];
```

`workflows/code/answer.js`:
```js
// The answer for the chat window ("output") with the sources it was based on, plus the same
// data as fields for "04 Evaluate".
const { question, sources } = $("Build prompt").first().json;
const answer = $input.first().json.choices?.[0]?.message?.content ?? "";
const preview = (t) => (t.length > 300 ? t.slice(0, 300) + "…" : t).replace(/\s+/g, " ");
const list = sources.map((s, i) => `${i + 1}. ${s.source} · Score ${s.score.toFixed(2)} · ${preview(s.text)}`).join("\n");
return [{ json: { output: `${answer}\n\n📎 Quellen\n${list || "(keine)"}`, question, answer, sources } }];
```

Note the test expects the preview of 400 × "x" to be 300 × "x" + "…" — `replace(/\s+/g," ")` does not change it.

- [ ] **Step 4: Run node tests** — expected: PASS.
- [ ] **Step 5: Commit** — `feat(workflows): chat prompt and answer code`

---

### Task 8: Code — evaluation scoring, run summary, results page

**Files:**
- Create: `workflows/code/score-question.js`, `workflows/code/judge-request.js`, `workflows/code/summarise-run.js`, `workflows/code/results-page.js`
- Test: `workflows/tests/evaluate.test.mjs`

Evaluate data flow (spec §7): Run label (Set: `label`) → Golden set (Code, 9 items) → Call Chat (Execute Workflow, once per item) → Merge (combine by position with Golden set) → Score question → Judge request (Code, builds the HTTP body) → Judge (HTTP chat completion) → Summarise run (reads the scored questions from "Score question" by position) → Save run (Data Table insert).

Matching rule (golden set header): case-insensitive, **whitespace ignored** → normalise with `toLowerCase().replace(/\s+/g, "")`.

- [ ] **Step 1: Write failing tests** — `workflows/tests/evaluate.test.mjs`

```js
import { test } from "node:test";
import assert from "node:assert/strict";
import { runCode } from "./harness.mjs";

const q = (over) => ({ id: "q01", question: "Wie viele Tage?", source_file: "A.pdf", expected_keywords: ["3"],
  answer_marker: "bis zu 3 Tage pro Woche", answer: "Bis zu 3 Tage.", sources: [], ...over });
const src = (source, text, score = 0.7) => ({ source, text, score });

test("score: hit needs the right file and the marker (whitespace/case ignored)", async () => {
  const [hit, wrongFile, miss] = await runCode("score-question.js", [
    q({ sources: [src("A.pdf", "… BIS ZU 3\nTage pro Woche …")] }),
    q({ sources: [src("B.pdf", "bis zu 3 Tage pro Woche")] }),
    q({ sources: [src("A.pdf", "nichts")] }),
  ]);
  assert.equal(hit.hit, true); assert.equal(wrongFile.hit, false); assert.equal(miss.hit, false);
});

test("score: keywords and context noise", async () => {
  const [s] = await runCode("score-question.js", [q({ answer: "Es sind 3 Tage", sources: [src("A.pdf", "Seite 1 von 3 abc")] })]);
  assert.equal(s.keywords_ok, true);
  assert.equal(s.context_chars, 17);
  assert.equal(s.noise_chars, 13);
});

test("score: unanswerable question has no hit/keyword verdict", async () => {
  const [s] = await runCode("score-question.js", [q({ id: "q09", source_file: null, answer_marker: null, expected_keywords: [] })]);
  assert.equal(s.hit, null); assert.equal(s.keywords_ok, null);
});

test("judge request carries answer and chunks", async () => {
  const [r] = await runCode("judge-request.js", [q({ sources: [src("A.pdf", "Kontext X")] })]);
  assert.equal(r.temperature, 0);
  assert.match(r.messages[1].content, /Kontext X/);
  assert.match(r.messages[1].content, /Bis zu 3 Tage\./);
});

test("summarise: four metrics, q09 correct only if abstained, bad judge JSON = not faithful", async () => {
  const judged = (scored, reply) => ({ ...scored, choices: [{ message: { content: reply } }] });
  const items = [
    judged({ ...q(), hit: true, keywords_ok: true, context_chars: 100, noise_chars: 20 }, '{"supported": true, "abstained": false}'),
    judged({ ...q({ id: "q02" }), hit: false, keywords_ok: false, context_chars: 100, noise_chars: 0 }, "kein json"),
    judged({ ...q({ id: "q09", answer_marker: null }), hit: null, keywords_ok: null, context_chars: 0, noise_chars: 0 }, '```json\n{"supported": true, "abstained": true}\n```'),
  ];
  const [run] = await runCode("summarise-run.js", items, { "Run label": [{ label: "naive" }] });
  assert.equal(run.label, "naive");
  assert.equal(run.hit_rate, 0.5);            // q01 yes, q02 no
  assert.equal(run.correctness, 2 / 3);       // q01 keywords, q09 abstained
  assert.equal(run.faithfulness, 2 / 3);      // q02 judge reply unparseable
  assert.equal(run.context_noise, 0.1);       // 20 / 200
  const details = JSON.parse(run.details);
  assert.equal(details.length, 3);
  assert.equal(details[1].faithful, false);
  assert.match(details[1].judge_error, /not JSON/);
  assert.ok(!Number.isNaN(Date.parse(run.run_at)));
});

test("results page: history newest first, per-question table of the latest run, empty state", async () => {
  const row = (label, at, hit) => ({ label, run_at: at, hit_rate: hit, correctness: 0.5, faithfulness: 0.5, context_noise: 0.3,
    details: JSON.stringify([{ id: "q01", question: "Wie <viele>?", hit: true, correct: true, faithful: true, answer: "3", top_source: "A.pdf", top_score: 0.8 }]) });
  const [page] = await runCode("results-page.js", [row("naive", "2026-12-01T09:00:00Z", 0.25), row("+boilerplate", "2026-12-01T10:00:00Z", 0.5)]);
  assert.ok(page.html.indexOf("+boilerplate") < page.html.indexOf("naive"));
  assert.match(page.html, /Wie &lt;viele&gt;\?/);
  assert.match(page.html, /50 %/);
  const [empty] = await runCode("results-page.js", [{}]);
  assert.match(empty.html, /No runs yet/);
});
```

- [ ] **Step 2: Run node tests** — expected: FAIL.

- [ ] **Step 3: Create `workflows/code/score-question.js`**

```js
// Scores one golden question from what "02 Chat" returned (deterministic parts only).
//   hit          a retrieved chunk comes from the expected file and contains the answer marker
//   keywords_ok  every expected keyword appears in the answer
//   noise        characters of known boilerplate in the retrieved chunks
// Case and whitespace are ignored when matching.
// @include boilerplate.js
const norm = (s) => String(s ?? "").toLowerCase().replace(/\s+/g, "");
return $input.all().map(({ json: q }) => {
  const sources = q.sources ?? [];
  const hit = q.answer_marker
    ? sources.some((s) => s.source === q.source_file && norm(s.text).includes(norm(q.answer_marker)))
    : null;
  const keywords = q.expected_keywords ?? [];
  const keywords_ok = keywords.length ? keywords.every((k) => norm(q.answer).includes(norm(k))) : null;
  return { json: { ...q, hit, keywords_ok,
    context_chars: sources.reduce((n, s) => n + s.text.length, 0),
    noise_chars: sources.reduce((n, s) => n + boilerplateChars(s.text), 0) } };
});
```

- [ ] **Step 4: Create `workflows/code/judge-request.js`** (`__CHAT_MODEL__` is NOT allowed in code files; the model is set in the HTTP node body: `{{ { ...$json, model: "__CHAT_MODEL__" } }}` — see Task 14)

```js
// Builds the request for the LLM judge: is every statement in the answer supported by the
// retrieved chunks, and did the answer say that the documents do not contain the information?
const SYSTEM = "Du bewertest Antworten eines RAG-Systems. Antworte ausschließlich mit JSON: " +
  '{"supported": true|false, "abstained": true|false}. ' +
  "supported = jede Aussage der Antwort ist durch den Kontext belegt (eine Antwort, die nur sagt, " +
  "dass die Information fehlt, gilt als belegt). abstained = die Antwort sagt, dass die Dokumente " +
  "die Information nicht enthalten.";
return $input.all().map(({ json: q }) => {
  const context = (q.sources ?? []).map((s, i) => `[${i + 1}] (${s.source})\n${s.text}`).join("\n\n") || "(kein Kontext)";
  return { json: { temperature: 0, messages: [
    { role: "system", content: SYSTEM },
    { role: "user", content: `Kontext:\n${context}\n\nFrage: ${q.question}\n\nAntwort:\n${q.answer}` },
  ] } };
});
```

- [ ] **Step 5: Create `workflows/code/summarise-run.js`**

```js
// Combines the per-question scores and the judge's verdicts into one evaluation run.
function parseJudge(reply) {
  const match = String(reply ?? "").match(/\{[\s\S]*\}/);
  try {
    const j = JSON.parse(match[0]);
    return { supported: j.supported === true, abstained: j.abstained === true };
  } catch {
    return { supported: false, abstained: false, error: `judge reply is not JSON: ${String(reply).slice(0, 120)}` };
  }
}
const share = (list) => (list.length ? list.filter(Boolean).length / list.length : 0);

const details = $input.all().map(({ json: q }) => {
  const verdict = parseJudge(q.choices?.[0]?.message?.content);
  const correct = q.answer_marker ? q.keywords_ok === true : verdict.abstained;
  const top = (q.sources ?? [])[0];
  return { id: q.id, question: q.question, hit: q.hit, correct, faithful: verdict.supported,
    answer: String(q.answer ?? "").slice(0, 500), top_source: top?.source ?? null, top_score: top?.score ?? null,
    context_chars: q.context_chars, noise_chars: q.noise_chars, ...(verdict.error ? { judge_error: verdict.error } : {}) };
});
const answerable = details.filter((d) => d.hit !== null);
const chars = details.reduce((n, d) => n + d.context_chars, 0);
return [{ json: {
  label: $("Run label").first().json.label,
  run_at: new Date().toISOString(),
  hit_rate: share(answerable.map((d) => d.hit)),
  correctness: share(details.map((d) => d.correct)),
  faithfulness: share(details.map((d) => d.faithful)),
  context_noise: chars ? details.reduce((n, d) => n + d.noise_chars, 0) / chars : 0,
  details: JSON.stringify(details),
} }];
```

- [ ] **Step 6: Create `workflows/code/results-page.js`**

```js
// Results page: every evaluation run of this account, newest first, and the per-question
// breakdown of the latest run.
const escapeHtml = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const runs = $input.all().map((i) => i.json).filter((r) => r.label !== undefined)
  .sort((a, b) => String(b.run_at).localeCompare(String(a.run_at)));
const pct = (x) => `${Math.round(100 * x)} %`;
const style = `<style>
body{font-family:system-ui,sans-serif;margin:24px;max-width:1100px;color:#222}
table{border-collapse:collapse;margin:8px 0 24px} th,td{border:1px solid #ccc;padding:4px 8px;text-align:left;vertical-align:top}
th{background:#f3f3f3} .better{background:#dff3df} .worse{background:#fbe0e0} .legend{color:#555;font-size:14px}
</style>`;
const page = (body) => [{ json: { html: `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Evaluation results</title>${style}</head><body><h1>Evaluation results</h1>${body}</body></html>` } }];
if (runs.length === 0) return page(`<p>No runs yet: run <b>04 Evaluate</b>, then reload this page.</p>`);

const METRICS = [["hit_rate", "Hit rate@k", 1], ["correctness", "Correctness", 1], ["faithfulness", "Faithfulness", 1], ["context_noise", "Context noise", -1]];
const baseline = runs[runs.length - 1];
const cell = (run, [key, , dir]) => {
  const diff = (run[key] - baseline[key]) * dir;
  const cls = run === baseline || Math.abs(diff) < 0.005 ? "" : diff > 0 ? "better" : "worse";
  return `<td class="${cls}">${pct(run[key])}</td>`;
};
let body = `<p class="legend"><b>Hit rate@k</b>: the chunk with the answer was retrieved. <b>Correctness</b>: the answer contains the expected facts (q09: says the documents don't cover it). <b>Faithfulness</b>: everything in the answer is backed by the retrieved chunks (LLM judge). <b>Context noise</b>: share of boilerplate in the retrieved chunks (lower is better). Colours compare with the first run.</p>`;
body += `<h2>Runs</h2><table><tr><th>Label</th><th>Time</th>${METRICS.map((m) => `<th>${m[1]}</th>`).join("")}</tr>`;
for (const run of runs) {
  body += `<tr><td>${escapeHtml(run.label)}</td><td>${escapeHtml(new Date(run.run_at).toLocaleString("de-AT"))}</td>${METRICS.map((m) => cell(run, m)).join("")}</tr>`;
}
body += `</table>`;
const latest = runs[0];
const mark = (v) => (v === null ? "–" : v ? "✓" : "✗");
body += `<h2>Latest run: ${escapeHtml(latest.label)}</h2><table><tr><th>#</th><th>Question</th><th>Hit</th><th>Correct</th><th>Faithful</th><th>Answer</th><th>Top source</th></tr>`;
for (const d of JSON.parse(latest.details || "[]")) {
  body += `<tr><td>${escapeHtml(d.id)}</td><td>${escapeHtml(d.question)}</td><td>${mark(d.hit)}</td><td>${mark(d.correct)}</td><td>${mark(d.faithful)}</td><td>${escapeHtml(d.answer)}</td><td>${escapeHtml(d.top_source ?? "–")}${d.top_score != null ? ` (${Number(d.top_score).toFixed(2)})` : ""}</td></tr>`;
}
return page(body + `</table>`);
```

- [ ] **Step 7: Run node tests** — expected: PASS.
- [ ] **Step 8: Commit** — `feat(workflows): evaluation scoring, run summary and results page code`

---

## Milestone B: provisioner

### Task 9: Templates — code inlining and golden set

**Files:**
- Modify: `provisioner/lab/templates.py`, `provisioner/requirements.txt`, `docker-compose.yml` (provisioner service), `run-tests.sh`, `provisioner/lab/config.py`
- Test: `provisioner/tests/test_templates.py`, `provisioner/tests/test_config.py`

- [ ] **Step 1: Write failing tests** (append to `provisioner/tests/test_templates.py`)

```python
from lab.templates import code_placeholder, load_code, load_golden_set


def test_load_code_maps_files_to_placeholders_and_resolves_includes(tmp_path):
    code = tmp_path / "code"
    code.mkdir()
    (code / "shared.js").write_text("const X = 1;")
    (code / "format-fix.js").write_text("// @include shared.js\nreturn X;")
    loaded = load_code(tmp_path)
    assert loaded["__CODE_FORMAT_FIX__"] == "const X = 1;\nreturn X;"
    assert code_placeholder("rows-as-records.js") == "__CODE_ROWS_AS_RECORDS__"


def test_code_files_must_not_contain_placeholders(tmp_path):
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "bad.js").write_text('const m = "__CHAT_MODEL__";')
    with pytest.raises(TemplateError, match="bad.js"):
        load_code(tmp_path)


def test_load_golden_set_drops_instructor_fields(tmp_path):
    path = tmp_path / "golden.yaml"
    path.write_text("- id: q01\n  question: Wie?\n  source_file: A.pdf\n  expected_keywords: ['3']\n"
                    "  answer_marker: bis\n  problem: boilerplate\n  naive_behaviour: x\n  fixed_behaviour: y\n")
    assert load_golden_set(path) == [{"id": "q01", "question": "Wie?", "source_file": "A.pdf",
                                      "expected_keywords": ["3"], "answer_marker": "bis"}]
```

And in `provisioner/tests/test_config.py` a test that `Settings.from_env(minimal)` has `chat_model == "uni-gpt"` and `golden_set == "/golden-set.yaml"`, and that `LAB_CHAT_MODEL=uni-claude` overrides it (copy the minimal env dict used by the existing tests in that file).

- [ ] **Step 2: Run** `docker build -q -t rag-lab-provisioner-test provisioner >/dev/null && docker run --rm -v "$PWD/workflows:/workflows:ro" rag-lab-provisioner-test pytest -q tests/test_templates.py tests/test_config.py` — expected: FAIL (ImportError).

- [ ] **Step 3: Implement** — add to `provisioner/lab/templates.py`:

```python
import yaml

_INCLUDE = re.compile(r"^// @include (\S+)$", re.MULTILINE)
GOLDEN_FIELDS = ("id", "question", "source_file", "expected_keywords", "answer_marker")


def code_placeholder(filename: str) -> str:
    return "__CODE_" + Path(filename).stem.upper().replace("-", "_") + "__"


def _resolve(directory: Path, filename: str) -> str:
    source = (directory / filename).read_text()
    return _INCLUDE.sub(lambda m: _resolve(directory, m.group(1)), source)


def load_code(workflows_dir: Path) -> dict[str, str]:
    """Code-node bodies from workflows/code/*.js, keyed by their placeholder (__CODE_FORMAT_FIX__ ...)."""
    directory = Path(workflows_dir) / "code"
    code = {}
    for path in sorted(directory.glob("*.js")):
        body = _resolve(directory, path.name)
        if _PLACEHOLDER.search(body):
            raise TemplateError(f"{path.name} contains a placeholder; code files must be account-independent")
        code[code_placeholder(path.name)] = body
    return code


def load_golden_set(path: Path) -> list[dict]:
    """The golden questions without the instructor notes (problem, naive/fixed behaviour)."""
    return [{field: q.get(field) for field in GOLDEN_FIELDS} for q in yaml.safe_load(Path(path).read_text())]
```

`provisioner/requirements.txt`: add `PyYAML==` with the same version pin as `corpus/build/requirements.txt`.

`provisioner/lab/config.py`: add fields `chat_model: str` (`optional("LAB_CHAT_MODEL", "uni-gpt")`) and `golden_set: str` (`optional("LAB_GOLDEN_SET", "/golden-set.yaml")`).

`docker-compose.yml` provisioner volumes: add `- ./corpus/golden-set.yaml:/golden-set.yaml:ro`.

`run-tests.sh` provisioner line: add `-v "$PWD/corpus/golden-set.yaml:/golden-set.yaml:ro"`.

- [ ] **Step 4: Run** the provisioner suite — expected: PASS.
- [ ] **Step 5: Commit** — `feat(provisioner): inline Code-node files and the golden set into templates`

---

### Task 10: n8n client — data tables, publish, run, executions

**Files:**
- Modify: `provisioner/lab/n8n.py`
- Create: `provisioner/lab/flatted.py`
- Test: `provisioner/tests/test_n8n.py`, `provisioner/tests/test_flatted.py`

Verified endpoints (spike, spec §2):
- `GET /rest/projects/personal` → `data.id`
- `GET /rest/projects/{pid}/data-tables` → `data.data` (list of `{id, name, …}`)
- `POST /rest/projects/{pid}/data-tables` body `{name, columns:[{name, type}]}` → `data.id` (types: `string`, `number`, `boolean`, `date`)
- `DELETE /rest/projects/{pid}/data-tables/{id}`
- `GET /rest/projects/{pid}/data-tables/{id}/rows` → `data.data` (rows)
- `GET /rest/workflows/{id}` → `data` (incl. `active`, `versionId`, `nodes`, `connections`)
- `PATCH /rest/workflows/{id}` body `{nodes, connections, versionId}`
- `POST /rest/workflows/{id}/activate` body `{versionId}`
- `POST /rest/workflows/{id}/run` body `{triggerToStartFrom: {name}}` → `data.executionId`
- `GET /rest/executions/{id}` → `data` with `status` and `data` (flatted string)

- [ ] **Step 1: Write failing tests** — append to `provisioner/tests/test_n8n.py` (use the file's `make_client(handler)` pattern):

```python
def test_data_table_calls():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path, json.loads(request.content) if request.content else None))
        if request.url.path == "/rest/projects/personal":
            return httpx.Response(200, json={"data": {"id": "P1"}})
        if request.method == "GET" and request.url.path.endswith("/rows"):
            return httpx.Response(200, json={"data": {"count": 1, "data": [{"label": "naive"}]}})
        if request.method == "GET":
            return httpx.Response(200, json={"data": {"count": 1, "data": [{"id": "T1", "name": "Evaluation runs"}]}})
        if request.method == "POST":
            return httpx.Response(200, json={"data": {"id": "T2"}})
        return httpx.Response(200, json={"data": True})

    c = make_client(handler)
    assert c.personal_project_id() == "P1"
    assert c.list_data_tables("P1") == [{"id": "T1", "name": "Evaluation runs"}]
    assert c.create_data_table("P1", "Evaluation runs", [{"name": "label", "type": "string"}]) == "T2"
    assert c.list_data_table_rows("P1", "T1") == [{"label": "naive"}]
    c.delete_data_table("P1", "T1")
    assert calls[2] == ("POST", "/rest/projects/P1/data-tables",
                        {"name": "Evaluation runs", "columns": [{"name": "label", "type": "string"}]})
    assert calls[-1][:2] == ("DELETE", "/rest/projects/P1/data-tables/T1")


def test_workflow_update_activate_run_and_execution():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path, json.loads(request.content) if request.content else None))
        if request.url.path.endswith("/run"):
            return httpx.Response(200, json={"data": {"executionId": "42"}})
        if request.url.path.startswith("/rest/executions/"):
            return httpx.Response(200, json={"data": {"status": "success", "data": "[]"}})
        return httpx.Response(200, json={"data": {"id": "W1", "versionId": "v2", "active": True}})

    c = make_client(handler)
    assert c.get_workflow("W1")["versionId"] == "v2"
    c.update_workflow("W1", {"nodes": [1], "connections": {}, "versionId": "v1", "name": "x"})
    c.activate_workflow("W1", "v2")
    assert c.run_workflow("W1", "Start") == "42"
    assert c.get_execution("42")["status"] == "success"
    assert calls[1] == ("PATCH", "/rest/workflows/W1", {"nodes": [1], "connections": {}, "versionId": "v1"})
    assert calls[2] == ("POST", "/rest/workflows/W1/activate", {"versionId": "v2"})
    assert calls[3] == ("POST", "/rest/workflows/W1/run", {"triggerToStartFrom": {"name": "Start"}})
```

`provisioner/tests/test_flatted.py`:
```python
from lab.flatted import parse


def test_parse_resolves_string_references_and_cycles():
    # flatted.stringify({a: "x", b: [1, "x"], self: <root>})
    root = parse('[{"a":"1","b":"2","self":"0"},"x",[1,"1"]]')
    assert root["a"] == "x"
    assert root["b"] == [1, "x"]
    assert root["self"] is root
```

- [ ] **Step 2: Run** — expected: FAIL.

- [ ] **Step 3: Implement.** `provisioner/lab/flatted.py`:

```python
"""Parser for the "flatted" format n8n uses for execution data (npm package `flatted`).

Every object, array and string is stored once in a top-level array; inside objects and arrays,
strings are indices (as strings) into that array. Numbers, booleans and null stay inline.
"""
import json


def parse(text: str):
    values = json.loads(text)
    resolved: dict[int, object] = {}

    def ref(value):
        return resolve(int(value)) if isinstance(value, str) else value

    def resolve(index: int):
        if index in resolved:
            return resolved[index]
        value = values[index]
        if isinstance(value, list):
            out = resolved[index] = []
            out.extend(ref(v) for v in value)
        elif isinstance(value, dict):
            out = resolved[index] = {}
            out.update((k, ref(v)) for k, v in value.items())
        else:
            out = resolved[index] = value
        return out

    return resolve(0)
```

Add to `N8nClient` in `provisioner/lab/n8n.py` (below the workflow methods):

```python
    def get_workflow(self, workflow_id: str) -> dict:
        return self._call("GET", f"/rest/workflows/{workflow_id}")

    def update_workflow(self, workflow_id: str, workflow: dict) -> None:
        """Saves nodes and connections (a new draft); versionId guards against overwriting a newer save."""
        body = {key: workflow[key] for key in ("nodes", "connections", "versionId")}
        self._call("PATCH", f"/rest/workflows/{workflow_id}", json=body)

    def activate_workflow(self, workflow_id: str, version_id: str) -> None:
        """Publishes the given version (n8n 2.x: 'publish'); webhooks go live about 1 s later."""
        self._call("POST", f"/rest/workflows/{workflow_id}/activate", json={"versionId": version_id})

    def run_workflow(self, workflow_id: str, trigger: str) -> str:
        """Starts a manual run from the named trigger node, like the editor's Execute button."""
        body = {"triggerToStartFrom": {"name": trigger}}
        return self._call("POST", f"/rest/workflows/{workflow_id}/run", json=body)["executionId"]

    def get_execution(self, execution_id: str) -> dict:
        return self._call("GET", f"/rest/executions/{execution_id}")

    # ---- data tables (per personal project)

    def personal_project_id(self) -> str:
        return self._call("GET", "/rest/projects/personal")["id"]

    def list_data_tables(self, project_id: str) -> list[dict]:
        return self._call("GET", f"/rest/projects/{project_id}/data-tables")["data"]

    def create_data_table(self, project_id: str, name: str, columns: list[dict]) -> str:
        body = {"name": name, "columns": columns}
        return self._call("POST", f"/rest/projects/{project_id}/data-tables", json=body)["id"]

    def delete_data_table(self, project_id: str, table_id: str) -> None:
        self._call("DELETE", f"/rest/projects/{project_id}/data-tables/{table_id}")

    def list_data_table_rows(self, project_id: str, table_id: str) -> list[dict]:
        return self._call("GET", f"/rest/projects/{project_id}/data-tables/{table_id}/rows")["data"]
```

- [ ] **Step 4: Run** — expected: PASS. Then verify against the live stack (read-only), as tutor02, using a throwaway Python snippet inside the provisioner container (`lab` helper runs `python -m lab`; use `compose run --rm --user "$(stat -c %u:%g state)" -e HOME=/tmp provisioner python -c "…"` with `AccountStore` to log in): `personal_project_id()` and `list_data_tables()` return without error.
- [ ] **Step 5: Commit** — `feat(provisioner): n8n data tables, publish, manual runs, executions`

---

### Task 11: Provisioning order, Data Table, pages, check account

**Files:**
- Modify: `provisioner/lab/accounts.py`, `provisioner/lab/provision.py`, `provisioner/lab/__main__.py`, `provisioner/lab/handouts.py`, `provisioner/tests/fakes.py`, `reset.sh`
- Test: `provisioner/tests/test_provision.py`, `provisioner/tests/test_accounts.py`, `provisioner/tests/test_access_handouts.py`, `provisioner/tests/test_cli.py`

Behaviour (spec §10):
- `CHECK_ACCOUNT = "ragcheck"`; `AccountStore.accounts()` stays the 10 student-facing accounts; new `AccountStore.provisioned()` = those + ragcheck. `setup` iterates `provisioned()`. `reset` accepts `ragcheck`. Handouts and per-account checks keep using `accounts()`. `display_name` for `ragcheck` = `("Rag", "Check")`.
- `_ensure_content`: credentials as today → personal project → ensure Data Table `"Evaluation runs"` (columns spec §7.3) → render and create templates in filename order; after "02 Chat" exists, `__CHAT_WORKFLOW_ID__` is its ID → publish `"03 Chunk inspector"` and `"05 Results"` if not active.
- `_wipe` additionally deletes all data tables of the personal project.
- Provisioner constructor gets `code: dict[str, str]` and `golden_set: list[dict]`.

- [ ] **Step 1: Extend the fakes** (`provisioner/tests/fakes.py`) — server gets `tables = {}` (email → {id: {"name", "columns"}}), `active = set()` (workflow ids); client gets:

```python
    def personal_project_id(self):
        return f"p-{self.email}"

    def list_data_tables(self, project_id):
        return [{"id": i, "name": t["name"]} for i, t in self.s.tables.get(self.email, {}).items()]

    def create_data_table(self, project_id, name, columns):
        tid = f"t{next(_ids)}"
        self.s.tables.setdefault(self.email, {})[tid] = {"name": name, "columns": columns}
        return tid

    def delete_data_table(self, project_id, table_id):
        del self.s.tables[self.email][table_id]
        self.s.deleted.append(("table", table_id))

    def get_workflow(self, wid):
        wf = self.s.workflows[self.email][wid]
        return {**wf, "id": wid, "versionId": f"v-{wid}", "active": wid in self.s.active}

    def activate_workflow(self, wid, version_id):
        assert version_id == f"v-{wid}"
        self.s.active.add(wid)
```

- [ ] **Step 2: Write failing tests** in `provisioner/tests/test_provision.py`. Replace the single `TEMPLATE` usage in the `env` fixture with a set of minimal templates that exercise the order:

```python
def tpl(name, **params):
    return json.dumps({"name": name, "nodes": [{"parameters": params}], "connections": {}, "settings": {}})

TEMPLATES = [
    ("00.json", TEMPLATE),
    ("02-chat.json", tpl("02 Chat", m="__CHAT_MODEL__", code="__CODE_ANSWER__")),
    ("03-chunks.json", tpl("03 Chunk inspector", path="__ACCOUNT__/chunks")),
    ("04-evaluate.json", tpl("04 Evaluate", chat="__CHAT_WORKFLOW_ID__", table="__RUNS_TABLE_ID__", golden="__GOLDEN_SET__")),
    ("05-results.json", tpl("05 Results", table="__RUNS_TABLE_ID__")),
]
CODE = {"__CODE_ANSWER__": "return [];"}
GOLDEN = [{"id": "q01", "question": "Wie?"}]
```

(Pass `TEMPLATES, code=CODE, golden_set=GOLDEN` to `Provisioner` in the fixture.) Tests:

```python
def test_setup_creates_table_links_chat_and_publishes_pages(env):
    prov, server, _, _, store = env
    prov.setup()
    acc = store.get("student03")
    (table_id, table), = server.tables[acc.email].items()
    assert table["name"] == "Evaluation runs"
    assert [c["name"] for c in table["columns"]] == ["label", "run_at", "hit_rate", "correctness",
                                                    "faithfulness", "context_noise", "details"]
    wfs = {w["name"]: (i, w) for i, w in server.workflows[acc.email].items()}
    chat_id = wfs["02 Chat"][0]
    params = wfs["04 Evaluate"][1]["nodes"][0]["parameters"]
    assert params["chat"] == chat_id and params["table"] == table_id
    assert json.loads(params["golden"]) == GOLDEN
    assert wfs["02 Chat"][1]["nodes"][0]["parameters"] == {"m": "uni-gpt", "code": "return [];"}
    assert {wfs["03 Chunk inspector"][0], wfs["05 Results"][0]} <= server.active
    assert wfs["04 Evaluate"][0] not in server.active


def test_setup_twice_keeps_table_and_workflows(env):
    prov, server, _, _, store = env
    prov.setup()
    email = store.get("student03").email
    tables, wfs = dict(server.tables[email]), dict(server.workflows[email])
    prov.setup()
    assert server.tables[email] == tables and server.workflows[email].keys() == wfs.keys()


def test_setup_also_provisions_the_check_account(env):
    prov, server, _, _, store = env
    prov.setup()
    assert "ragcheck@lab.local" in server.users
    assert "ragcheck" not in [a.name for a in store.accounts()]


def test_reset_drops_and_recreates_the_table(env):
    prov, server, _, _, store = env
    prov.setup()
    email = store.get("student03").email
    (old,) = server.tables[email]
    prov.reset(["student03"])
    assert ("table", old) in server.deleted
    (new,) = server.tables[email]
    assert new != old
```

Update the existing test `test_setup_provisions_owner_users_keys_credentials_and_workflows`: `len(server.users) == 11`, and it picks the 00 workflow by name instead of unpacking a single workflow. In `test_accounts.py` add a test for `provisioned()` and `display_name` of ragcheck; in `test_cli.py` a test that `reset ragcheck` passes argument validation (follow the existing CLI test style).

- [ ] **Step 3: Run** — expected: FAIL.

- [ ] **Step 4: Implement.**

`provisioner/lab/accounts.py`:
```python
ACCOUNT_NAMES = [f"student{i:02d}" for i in range(1, 9)] + ["tutor01", "tutor02"]
CHECK_ACCOUNT = "ragcheck"  # hidden account used only by check.sh --rag; not on handouts
```
In `AccountStore.__init__` loop over `ACCOUNT_NAMES + [CHECK_ACCOUNT]`; add
```python
    def provisioned(self) -> list[Account]:
        """Every account setup provisions: the student-facing ones plus the check account."""
        return self.accounts() + [self._accounts[CHECK_ACCOUNT]]
```
`display_name`: `match = re.fullmatch(r"([a-z]+)(\d+)", self.name); return (match[1].capitalize(), match[2]) if match else ("Rag", "Check")`.
`config.py`: the owner-email collision check uses `ACCOUNT_NAMES + [CHECK_ACCOUNT]`.

`provisioner/lab/provision.py` — constants and new `_ensure_content` tail:

```python
TABLE_RUNS = "Evaluation runs"
RUNS_COLUMNS = [{"name": "label", "type": "string"}, {"name": "run_at", "type": "date"},
                {"name": "hit_rate", "type": "number"}, {"name": "correctness", "type": "number"},
                {"name": "faithfulness", "type": "number"}, {"name": "context_noise", "type": "number"},
                {"name": "details", "type": "string"}]
WF_CHAT = "02 Chat"
PAGES = ("03 Chunk inspector", "05 Results")  # published, so their webhook URLs work
```

```python
        project = session.personal_project_id()
        tables = {t["name"]: t["id"] for t in session.list_data_tables(project)}
        table_id = tables.get(TABLE_RUNS) or session.create_data_table(project, TABLE_RUNS, RUNS_COLUMNS)

        values = {
            ...existing entries...,
            "__CHAT_MODEL__": self.settings.chat_model,
            "__DOCLING_URL__": self.settings.docling_url,
            "__RUNS_TABLE_ID__": table_id,
            "__GOLDEN_SET__": json.dumps(self.golden_set, ensure_ascii=False),
            **self.code,
        }
        existing = {wf["name"]: wf["id"] for wf in session.list_workflows()}
        for _, template in self.templates:  # filename order: 02 Chat is created before 04 Evaluate needs its id
            if WF_CHAT in existing:
                values["__CHAT_WORKFLOW_ID__"] = existing[WF_CHAT]
            workflow = render(template, values)
            if workflow["name"] not in existing:
                existing[workflow["name"]] = session.create_workflow(workflow)
        for name in PAGES:
            if name in existing:
                wf = session.get_workflow(existing[name])
                if not wf["active"]:
                    session.activate_workflow(wf["id"], wf["versionId"])
```

`setup()` loops over `self.store.provisioned()`. `_wipe` adds, before deleting the collection:
```python
        project = session.personal_project_id()
        for table in session.list_data_tables(project):
            session.delete_data_table(project, table["id"])
```

`__main__.py`: `Provisioner(..., load_templates(dir), code=load_code(dir), golden_set=load_golden_set(Path(settings.golden_set)))`; reset validation accepts `ACCOUNT_NAMES + [CHECK_ACCOUNT]`; `--all` stays the 10 accounts.

`reset.sh`: regex `^(student0[1-8]|tutor0[12]|ragcheck)$`, message lists ragcheck.

`handouts.py`: card gets two more rows (`Chunks` → `{url}webhook/{name}/chunks`, `Results` → `{url}webhook/{name}/results`; `url` already ends with `/`); update its test.

- [ ] **Step 5: Run** the provisioner suite — expected: PASS.
- [ ] **Step 6: Commit** — `feat(provisioner): data table, published pages, chat-id wiring, check account`

---

### Task 12: REST driver and dev commands

**Files:**
- Create: `provisioner/lab/rag.py`
- Modify: `provisioner/lab/__main__.py`
- Test: `provisioner/tests/test_rag.py`

`rag.py` is used by the integration check (Task 18) and, during template development (Tasks 13–17), through `lab rag-run`.

- [ ] **Step 1: Write failing tests** — `provisioner/tests/test_rag.py` (a small fake session; no FakeN8nServer needed):

```python
import pytest

from lab import rag


class Session:
    def __init__(self, statuses):
        self.workflows = {"W1": {"id": "W1", "name": "01 Index documents", "versionId": "v1", "connections": {},
                                 "nodes": [{"name": "Format fix", "disabled": True, "parameters": {}},
                                           {"name": "Read files", "parameters": {"fileSelector": "/lab/docs/*"}}]}}
        self.saved = None
        self.statuses = list(statuses)

    def list_workflows(self):
        return [{"id": i, "name": w["name"]} for i, w in self.workflows.items()]

    def get_workflow(self, wid):
        return self.workflows[wid]

    def update_workflow(self, wid, wf):
        self.saved = wf

    def run_workflow(self, wid, trigger):
        return "E1"

    def get_execution(self, eid):
        status = self.statuses.pop(0)
        data = '[{"resultData":"1"},{"error":"2","lastNodeExecuted":"3"},{"message":"4"},"Search","boom"]'
        return {"status": status, "data": data}


def test_configure_switches_nodes_and_parameters():
    s = Session([])
    rag.configure(s, "01 Index documents", enable=["Format fix"], parameters={"Read files": {"fileSelector": "/x"}})
    nodes = {n["name"]: n for n in s.saved["nodes"]}
    assert nodes["Format fix"]["disabled"] is False
    assert nodes["Read files"]["parameters"]["fileSelector"] == "/x"


def test_configure_rejects_unknown_nodes():
    with pytest.raises(rag.RagError, match="Nope"):
        rag.configure(Session([]), "01 Index documents", enable=["Nope"])


def test_run_waits_and_reports_errors():
    assert rag.run(Session(["running", "success"]), "01 Index documents", sleep=lambda s: None) == "E1"
    with pytest.raises(rag.RagError, match="Search: boom"):
        rag.run(Session(["error"]), "01 Index documents", sleep=lambda s: None)
```

- [ ] **Step 2: Run** — expected: FAIL.

- [ ] **Step 3: Implement `provisioner/lab/rag.py`**

```python
"""Drives an account's RAG workflows over n8n's REST API: switch fixes, run, read results."""
import json
import time

from .flatted import parse
from .provision import TABLE_RUNS, WF_CHAT

WF_INDEX = "01 Index documents"
WF_EVALUATE = "04 Evaluate"
INDEX_FIXES = ("Remove boilerplate", "Format fix", "Rows as records", "Use Docling")
CHAT_FIXES = ("Score threshold", "Strict prompt")
DOCS_ALL = "/lab/docs/*"
DOCS_WITHOUT_2023 = "/lab/docs/!(*_2023*)"  # verified in Task 13; the instructor shows students this pattern
RUNNING = {"new", "running", "waiting"}


class RagError(RuntimeError):
    pass


def workflow_id(session, name: str) -> str:
    for wf in session.list_workflows():
        if wf["name"] == name:
            return wf["id"]
    raise RagError(f'workflow "{name}" not found (run setup or reset first)')


def configure(session, name: str, enable=(), disable=(), parameters: dict | None = None) -> None:
    """Enables/disables nodes and overrides node parameters, then saves the workflow (as a student would)."""
    wf = session.get_workflow(workflow_id(session, name))
    nodes = {node["name"]: node for node in wf["nodes"]}
    wanted = [*enable, *disable, *(parameters or {})]
    unknown = [n for n in wanted if n not in nodes]
    if unknown:
        raise RagError(f'{name}: no node named {", ".join(unknown)}')
    for n in enable:
        nodes[n]["disabled"] = False
    for n in disable:
        nodes[n]["disabled"] = True
    for n, params in (parameters or {}).items():
        nodes[n]["parameters"].update(params)
    session.update_workflow(wf["id"], wf)


def run(session, name: str, trigger: str = "Start", timeout: float = 1800, sleep=time.sleep) -> str:
    """Starts a manual run and waits for it; raises RagError with n8n's error message on failure."""
    execution_id = session.run_workflow(workflow_id(session, name), trigger)
    waited = 0.0
    while True:
        execution = session.get_execution(execution_id)
        if execution["status"] not in RUNNING:
            break
        if waited >= timeout:
            raise RagError(f"{name}: still running after {timeout:.0f}s (execution {execution_id})")
        sleep(2)
        waited += 2
    if execution["status"] != "success":
        result = parse(execution["data"]).get("resultData", {}) if execution.get("data") else {}
        error = (result.get("error") or {}).get("message", "no error message")
        raise RagError(f'{name} {execution["status"]}: {result.get("lastNodeExecuted", "?")}: {error}')
    return execution_id


def latest_run(session) -> dict:
    project = session.personal_project_id()
    table = next((t for t in session.list_data_tables(project) if t["name"] == TABLE_RUNS), None)
    if table is None:
        raise RagError(f'data table "{TABLE_RUNS}" missing')
    rows = session.list_data_table_rows(project, table["id"])
    if not rows:
        raise RagError("no evaluation run saved")
    run_ = max(rows, key=lambda r: str(r["run_at"]))
    return {**run_, "details": json.loads(run_["details"])}
```

Add CLI subcommand to `__main__.py` (for development and the instructor):
`lab rag-run <account> <workflow name>` → logs in as the account (`store.get(name)` incl. ragcheck), `rag.run(...)`, prints `ok <execution id>` or the RagError and exits 1. Place its handling after `settings`/`store` are built, before the Provisioner is constructed.

- [ ] **Step 4: Run** the suite — expected: PASS.
- [ ] **Step 5: Commit** — `feat(provisioner): REST driver for RAG workflows`

---

## Milestone C: workflow templates (built against the live dev stack)

### How to build a template (applies to Tasks 13–17)

There is no UI for agents, so templates are written as JSON and checked against the running stack:

1. **Look up node parameters in the n8n source**, never guess them. Node definitions live in the n8n container:
   - base nodes: `$(readlink -f /usr/local/lib/node_modules/n8n/node_modules/n8n-nodes-base)/dist/nodes/<Node>/…`
   - LangChain nodes: `$(readlink -f /usr/local/lib/node_modules/n8n/node_modules/@n8n/n8n-nodes-langchain)/dist/nodes/…`
   Use the highest `typeVersion` the node declares (`description.version` / `defaultVersion`). Read the `properties` to get parameter names, option names and `displayOptions`.
2. **Write the template** in `workflows/NN-name.json` with the same shape as `workflows/00-connection-test.json`: stable node `id`s (`c0a1e3f0-0000-4000-8000-0000000NNxxx`), positions on a left-to-right grid (x step 220, y step 160), `settings: {"executionOrder": "v1"}`, placeholders for every account-specific value, `"jsCode": "__CODE_<FILE>__"` for Code nodes (mode `runOnceForAllItems`). Fix nodes carry `"disabled": true`.
3. **Load and run it** on the hidden account:
   ```bash
   source scripts/lib.sh
   lab reset ragcheck                       # re-imports every template for ragcheck
   lab rag-run ragcheck "01 Index documents"
   ```
   On failure the message names the node and n8n's error. Fix the template and repeat.
   To look at what was stored before the chunk inspector exists (Task 15), query Qdrant from the provisioner container:
   ```bash
   compose run --rm provisioner python -c "import httpx,os; print(httpx.post('http://qdrant:6333/collections/ragcheck/points/scroll', headers={'api-key': os.environ['QDRANT_API_KEY']}, json={'limit': 5, 'with_payload': True}).json())"
   ```
   After Task 15, use `curl -s http://localhost/webhook/ragcheck/chunks`.
4. **Add a provisioner unit test** in `provisioner/tests/test_workflow_templates.py` (created in Task 13) for the structural rules of the template.
5. **Sticky notes** (spec §12): one per workflow ("what this workflow does, how to run it") and one per fix node (**What it does / Why it matters for RAG / What to look for** — in the chunk inspector and on the results page). English, short (≤ 6 lines each). Never mention the 2023 file.

### Task 13: Template 01 Index documents

**Files:**
- Create: `workflows/01-index.json`, `provisioner/tests/test_workflow_templates.py`

Nodes (spec §4, in this order; types to verify in step 1 of the build procedure):

| Node name | Type | Key settings |
|---|---|---|
| Start | `n8n-nodes-base.manualTrigger` | |
| Clear collection | `n8n-nodes-base.httpRequest` | DELETE `__QDRANT_URL__/collections/__COLLECTION__`, predefined credential `qdrantApi` "Vector DB" (`__VECTOR_DB_CRED_ID__`), option *Never error* on (404 on first run), node setting `executeOnce: true` |
| Read files | `n8n-nodes-base.readWriteFile` | operation read, file selector `/lab/docs/*` |
| Switch by type | `n8n-nodes-base.switch` | rules on `{{ $binary.data.fileExtension }}`: `pdf` → output 0, `xlsx` → output 1 |
| Extract text | `n8n-nodes-base.extractFromFile` | operation `pdf`, keep the binary (option name from source: keep source = both) |
| Use Docling | `n8n-nodes-base.httpRequest` | **disabled**; POST `__DOCLING_URL__/v1/convert/file`, multipart form: `files` = binary field `data`, `to_formats` = `md`, `do_ocr` = `false`; timeout 300000 |
| Pick text | `n8n-nodes-base.code` | `__CODE_PICK_TEXT__` |
| Remove boilerplate | code | **disabled**; `__CODE_REMOVE_BOILERPLATE__` |
| Format fix | code | **disabled**; `__CODE_FORMAT_FIX__` |
| Read sheet | `n8n-nodes-base.extractFromFile` | operation `xlsx`, defaults |
| Rows as records | code | **disabled**; `__CODE_ROWS_AS_RECORDS__` |
| Sheet to text | code | `__CODE_SHEET_TO_TEXT__` |
| Store in Qdrant | `@n8n/n8n-nodes-langchain.vectorStoreQdrant` | mode insert, collection `__COLLECTION__` (resource locator, mode id), credential "Vector DB" |
| Embeddings | `@n8n/n8n-nodes-langchain.embeddingsOpenAi` | credential "Lab AI", model `__EMBED_MODEL__` → connected `ai_embedding` to Store in Qdrant |
| Data loader | `@n8n/n8n-nodes-langchain.documentDefaultDataLoader` | data type JSON, mode "specific data": `{{ $json.text }}`; metadata `source` = `{{ $json.source }}`, `type` = `{{ $json.type }}`; text splitting custom → `ai_document` to Store in Qdrant |
| Text splitter | `@n8n/n8n-nodes-langchain.textSplitterRecursiveCharacterTextSplitter` | chunk size 800, overlap 100 → `ai_textSplitter` to Data loader |

Connections: Start → Clear collection → Read files → Switch; Switch[0] → Extract text → Use Docling → Pick text → Remove boilerplate → Format fix → Store in Qdrant; Switch[1] → Read sheet → Rows as records → Sheet to text → Store in Qdrant.

Sticky note "Embedding model" next to Embeddings: the same model must be set in "02 Chat → Embed question", otherwise retrieval compares vectors from different models.

- [ ] **Step 1: Write the structural test** — `provisioner/tests/test_workflow_templates.py`

```python
"""Structural rules for the shipped workflow templates (spec §4-§8, §11)."""
import json
from pathlib import Path

import pytest

from lab.templates import load_code, load_templates, render

ROOT = Path(__file__).resolve().parents[2] / "workflows"
if not ROOT.exists():  # inside the container, workflows/ is mounted at /workflows
    ROOT = Path("/workflows")

VALUES = {"__LAB_AI_CRED_ID__": "c1", "__VECTOR_DB_CRED_ID__": "c2", "__COLLECTION__": "student03",
          "__ACCOUNT__": "student03", "__LITELLM_URL__": "http://litellm:4000", "__QDRANT_URL__": "http://qdrant:6333",
          "__EMBED_MODEL__": "embed-bge-m3", "__CHAT_MODEL__": "uni-gpt", "__DOCLING_URL__": "http://docling:5001",
          "__RUNS_TABLE_ID__": "t1", "__CHAT_WORKFLOW_ID__": "w2", "__GOLDEN_SET__": "[]"}


def workflows():
    values = {**VALUES, **load_code(ROOT)}
    return {wf["name"]: wf for wf in (render(text, values) for _, text in load_templates(ROOT))}


def nodes(name):
    return {n["name"]: n for n in workflows()[name]["nodes"]}


def test_all_templates_render():
    assert set(workflows()) >= {"00 Connection test", "01 Index documents"}


@pytest.mark.parametrize("node", ["Use Docling", "Remove boilerplate", "Format fix", "Rows as records"])
def test_index_fixes_start_disabled(node):
    assert nodes("01 Index documents")[node].get("disabled") is True


def test_index_always_on_nodes_are_enabled():
    for name, node in nodes("01 Index documents").items():
        if name not in {"Use Docling", "Remove boilerplate", "Format fix", "Rows as records"}:
            assert not node.get("disabled"), name


def test_index_reads_all_documents_and_uses_the_account_collection():
    n = nodes("01 Index documents")
    assert "/lab/docs/*" in json.dumps(n["Read files"]["parameters"])
    assert "student03" in json.dumps(n["Store in Qdrant"]["parameters"])
    assert "student03" in json.dumps(n["Clear collection"]["parameters"])


def test_index_wiring_order():
    conns = workflows()["01 Index documents"]["connections"]
    follows = lambda a: [c["node"] for out in conns[a]["main"] for c in out]
    assert follows("Pick text") == ["Remove boilerplate"]
    assert follows("Remove boilerplate") == ["Format fix"]
    assert follows("Rows as records") == ["Sheet to text"]
```

- [ ] **Step 2: Build the template** following "How to build a template". Verify in this order and record findings in the commit message:
  1. Naive run succeeds: `lab rag-run ragcheck "01 Index documents"` → `ok`.
  2. Points were stored: use the Qdrant query from the build procedure (step 3) with `/points/count` → count > 0.
  3. Enable each fix alone with `rag.configure` (write a scratch script under the session scratchpad, not in the repo) and re-run; each run succeeds.
  4. **Verify the exclusion pattern** `DOCS_WITHOUT_2023` (`/lab/docs/!(*_2023*)`): with it, the Qdrant scroll contains no `source` ending in `_2023.pdf`, but contains the other four files. If n8n's file selector does not support this extglob, find a pattern that works (try `/lab/docs/*_2025*` is not acceptable — it excludes other files; try brace lists, then a negation with `!`), update `DOCS_WITHOUT_2023` in `rag.py` and note the working pattern for the README.
- [ ] **Step 3: Run** `./run-tests.sh` — expected: PASS.
- [ ] **Step 4: Commit** — `feat(workflows): 01 Index documents template`

### Task 14: Template 02 Chat (+ threshold calibration)

**Files:**
- Create: `workflows/02-chat.json`
- Modify: `provisioner/tests/test_workflow_templates.py`

| Node name | Type | Key settings |
|---|---|---|
| Chat | `@n8n/n8n-nodes-langchain.chatTrigger` | defaults (response from last node) |
| When called by Evaluate | `n8n-nodes-base.executeWorkflowTrigger` | input source passthrough |
| Question | code | `__CODE_QUESTION__` |
| Embed question | httpRequest | POST `__LITELLM_URL__/v1/embeddings`, credential openAiApi "Lab AI", JSON body `{{ { model: "__EMBED_MODEL__", input: $json.question } }}` |
| Search | httpRequest | POST `__QDRANT_URL__/collections/__COLLECTION__/points/search`, credential qdrantApi "Vector DB", JSON body `{{ { vector: $json.data[0].embedding, limit: 5, with_payload: true } }}` — the `limit` is top_k; sticky note says so |
| Retrieved chunks | code | `__CODE_RETRIEVED_CHUNKS__` |
| Score threshold | `n8n-nodes-base.filter` | **disabled**; condition `{{ $json.score }}` ≥ threshold (number); node setting `alwaysOutputData: true` |
| Build prompt | code | `__CODE_BUILD_PROMPT__` |
| Strict prompt | `n8n-nodes-base.set` | **disabled**; include other fields; sets `system_prompt` = the strict prompt (spec §5, German) |
| LLM | httpRequest | POST `__LITELLM_URL__/v1/chat/completions`, "Lab AI", JSON body `{{ { model: "__CHAT_MODEL__", temperature: 0.2, messages: [{role: "system", content: $json.system_prompt}, {role: "user", content: $json.user_prompt}] } }}` |
| Answer | code | `__CODE_ANSWER__` |

Connections: Chat → Question; When called by Evaluate → Question; Question → Embed question → Search → Retrieved chunks → Score threshold → Build prompt → Strict prompt → LLM → Answer.

- [ ] **Step 1: Extend the structural test**: fixes `Score threshold`, `Strict prompt` disabled; `Score threshold` has `alwaysOutputData: true`; Embed question body contains `embed-bge-m3`; LLM body contains `uni-gpt`; Search URL contains `student03`.
- [ ] **Step 2: Build and run.** A manual run needs a trigger with data. Run it through Evaluate later; for now add a scratch workflow (scratchpad, imported via `create_workflow` on ragcheck, deleted afterwards) with a manualTrigger → Set `question` → Execute Workflow (`02 Chat` by id), and run it with `rag.run`. Check that `Answer.output` contains `📎 Quellen`. Also test the chat UI path once with the Chat trigger: `POST http://localhost/webhook/<chat webhookId>/chat` is only available when published — skip; the editor's chat uses a manual run, which the instructor checks by hand once (note it in the commit).
- [ ] **Step 3: Calibrate the threshold.** With all index fixes enabled and the 2023 file excluded, collect the top-5 scores for every golden question (scratch script calling Chat through the scratch workflow). Pick the threshold so that every q01–q08 answer chunk (hit) scores ≥ threshold and q09's best chunk scores below it; prefer a round value (0.05 steps). If no value separates them, pick the highest value that keeps all q01–q08 hits and record that q09 relies on the strict prompt. Put the value in the template and the scores table in the commit message.
- [ ] **Step 4: Run** `./run-tests.sh` — PASS.
- [ ] **Step 5: Commit** — `feat(workflows): 02 Chat template, threshold calibrated to <value>`

### Task 15: Template 03 Chunk inspector

**Files:** Create `workflows/03-chunks.json`; modify the structural test.

| Node name | Type | Key settings |
|---|---|---|
| Open page | `n8n-nodes-base.webhook` | GET, path `__ACCOUNT__/chunks`, `webhookId` `__ACCOUNT__-chunks`, response mode "using Respond to Webhook node" |
| Read chunks | httpRequest | POST `__QDRANT_URL__/collections/__COLLECTION__/points/scroll`, "Vector DB", body `{"limit": 10000, "with_payload": true, "with_vector": false}`, option *Never error* on |
| Build page | code | `__CODE_CHUNKS_PAGE__` |
| Show page | `n8n-nodes-base.respondToWebhook` | respond with text `{{ $json.html }}`, header `Content-Type: text/html; charset=utf-8` |

- [ ] **Step 1: Structural test**: webhook path is `student03/chunks`, `webhookId` is `student03-chunks`; the workflow contains no `executeWorkflow` node (pages must not call sub-workflows, spec §2).
- [ ] **Step 2: Build**; `lab reset ragcheck`; `curl -s http://localhost/webhook/ragcheck/chunks | grep -c "No chunks yet"` → 1. Run 01 naive; reload → page lists 5 documents, `<mark>` present. With Remove boilerplate enabled and re-indexed → `% boilerplate` near 0 for the PDFs.
- [ ] **Step 3: Run tests; commit** — `feat(workflows): 03 Chunk inspector page`

### Task 16: Template 04 Evaluate

**Files:** Create `workflows/04-evaluate.json`; modify the structural test.

| Node name | Type | Key settings |
|---|---|---|
| Start | manualTrigger | |
| Run label | `n8n-nodes-base.set` | `label` = `naive`; sticky note: "Change the label before every run, e.g. `+boilerplate`. Save 02 Chat first — Evaluate runs its saved version." |
| Golden set | code | jsCode: `// The golden questions (answers are checked automatically).\nreturn __GOLDEN_SET__.map((q) => ({ json: q }));` (inline in the template, not a code file) |
| Call Chat | `n8n-nodes-base.executeWorkflow` | workflow by id `__CHAT_WORKFLOW_ID__`, mode "run once for each item", wait for completion |
| Add question | `n8n-nodes-base.merge` | combine by position: input 1 = Call Chat, input 2 = Golden set |
| Score question | code | `__CODE_SCORE_QUESTION__` |
| Judge request | code | `__CODE_JUDGE_REQUEST__` |
| Judge | httpRequest | POST `__LITELLM_URL__/v1/chat/completions`, "Lab AI", JSON body `{{ { ...$json, model: "__CHAT_MODEL__" } }}` |
| Summarise run | code | `__CODE_SUMMARISE_RUN__` — input = Judge responses; reads the scored questions from node "Score question" by position (no Merge: the judge's own `id` would overwrite the question id) |
| Save run | `n8n-nodes-base.dataTable` | insert row into table id `__RUNS_TABLE_ID__`, map columns automatically |

- [ ] **Step 1: Structural test**: Call Chat references `w2` (the test's `__CHAT_WORKFLOW_ID__`), Save run references `t1`, Golden set code contains the rendered list (render with `__GOLDEN_SET__` = `json.dumps(load_golden_set(<repo>/corpus/golden-set.yaml))` — mount is `/golden-set.yaml` in the container; fall back like `ROOT`), and contains no `problem`/`naive_behaviour` keys.
- [ ] **Step 2: Build**; `lab reset ragcheck`; `lab rag-run ragcheck "01 Index documents"`; `lab rag-run ragcheck "04 Evaluate"` → ok. Then `rag.latest_run` (scratch script) returns a row with 9 details and metrics in [0, 1].
- [ ] **Step 3: Run tests; commit** — `feat(workflows): 04 Evaluate template`

### Task 17: Template 05 Results

**Files:** Create `workflows/05-results.json`; modify the structural test.

| Node name | Type | Key settings |
|---|---|---|
| Open page | webhook | GET, path `__ACCOUNT__/results`, `webhookId` `__ACCOUNT__-results`, respond via node |
| Read runs | dataTable | get all rows of table `__RUNS_TABLE_ID__`; node setting `alwaysOutputData: true` (empty table → one empty item → empty state) |
| Build page | code | `__CODE_RESULTS_PAGE__` |
| Show page | respondToWebhook | as in 03 |

- [ ] **Step 1: Structural test**: path `student03/results`, `webhookId` `student03-results`, no `executeWorkflow` node.
- [ ] **Step 2: Build**; after `lab reset ragcheck`: `curl -s http://localhost/webhook/ragcheck/results | grep -c "No runs yet"` → 1. After 01 + 04: page shows one run row and nine question rows.
- [ ] **Step 3: Run tests; commit** — `feat(workflows): 05 Results page`

---

## Milestone D: integration check and docs

### Task 18: `check.sh --rag`

**Files:**
- Modify: `provisioner/lab/checks.py`, `provisioner/lab/__main__.py`, `check.sh`
- Test: `provisioner/tests/test_checks.py`

States (spec §11):

```python
STATES = {
    "naive": {},
    "simple+fixes": {"index_enable": ["Remove boilerplate", "Format fix", "Rows as records"],
                     "chat_enable": ["Score threshold", "Strict prompt"], "exclude_2023": True},
    "docling": {"index_enable": ["Use Docling", "Rows as records"],
                "chat_enable": ["Score threshold", "Strict prompt"], "exclude_2023": True},
}
```

Per state: `provisioner.reset(["ragcheck"])` → log in → `rag.configure` (01: enable list + `Read files` file selector `DOCS_WITHOUT_2023` if excluded; 02: chat list) → `rag.run` 01 → `rag.run` 04 → `rag.latest_run` → indexed sources (scroll Qdrant via `QdrantClient`, add `sources(collection) -> set[str]` that pages through `/points/scroll` with `with_payload: ["metadata"]`).

Assertions → `Result`s (add `warn: bool = False` to `Result`; `format_results` prints `WARN` for ok-but-warn lines and does not count them as failures):

| Check | Level |
|---|---|
| each state: 01 and 04 succeed; sources = 5 files (naive) / 4 files without `_2023` (fixed states) | FAIL |
| fixed states: `context_noise` < 0.5 × naive | FAIL |
| q05 `hit` (top-1): false in naive, true in both fixed states | FAIL |
| fixed states: `hit_rate` (top-1) ≥ 7/8 and > naive | FAIL |
| pages: `GET {n8n_url}/webhook/ragcheck/chunks` and `/results` → 200, contain "Chunk inspector" / "Evaluation results" | FAIL |
| fixed states: `correctness` ≥ 7/9; q09 `correct` | WARN |
| fixed states: `faithfulness` ≥ naive | WARN |

At the end, always `provisioner.reset(["ragcheck"])` (in `finally`).

- [ ] **Step 1: Write failing tests** in `test_checks.py` with a fake driver: make `run_rag_check(settings, store, n8n_factory, provisioner, qdrant, http_get, driver=rag)` take the driver module as a parameter; the fake provides `configure/run/latest_run` returning canned runs per state, so the tests assert: all PASS for good canned data; a FAIL line when q05 hits in naive; a WARN (not a failure) when correctness is 6/9; reset called first and last.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** `run_rag_check` and wire `lab check --rag`: with `--rag`, `lab check` runs only `run_rag_check` (it is slow). `check.sh` already passes `"$@"` to `lab check` and keeps its container/GPU sections; add a header comment line `./check.sh --rag   RAG regression on the hidden ragcheck account (~N min)` with the runtime measured in Step 5.
- [ ] **Step 4: Run tests** — PASS. **Step 5: Run live**: `./check.sh --rag`. Expected: all PASS (WARNs allowed). Record runtime and the three runs' metrics (they go into the README in Task 19). If a FAIL is genuine (e.g. q08 already hits naive), stop and report it — do not weaken the assertion without the user's decision.
- [ ] **Step 6: Commit** — `feat(check): RAG regression on the ragcheck account`

### Task 19: Docs, final setup run

**Files:** Modify `docs/superpowers/specs/2026-11-24-n8n-rag-lab-design.md`, `README.md`, `docs/superpowers/specs/2026-11-24-rag-workflows-design.md` (status line)

- [ ] **Step 1: Parent spec**: replace §4 and §5 with a short summary + pointer to the RAG workflows spec (same style as §3); in §2.4 mention the hidden `ragcheck` account; in §2.5 the `reset.sh` row mentions the Data Table and `check.sh` row mentions `--rag`.
- [ ] **Step 2: README instructor section** "Running the lecture": the lecture flow (spec §9) as numbered steps; the exclusion pattern for the 2023 file (from Task 13); the measured metrics table from Task 18 (naive / simple+fixes / docling) with date; troubleshooting: "numbers didn't change" → re-index forgotten / Chat not saved; "retrieval returns nothing" → embedding model differs between 01 and 02; "page 404" → `./setup.sh` re-publishes pages. Update the scripts table: `./check.sh --rag`, `./reset.sh ragcheck`.
- [ ] **Step 3: Spec status** → "Approved; implemented on branch rag-workflows".
- [ ] **Step 4: Run `./setup.sh`** (idempotent) on the dev stack and confirm with `lab check` that the 10 accounts still pass, and that a student account (`student01`) now has workflows 00–05 and both pages answer 200 (`curl -s -o /dev/null -w '%{http_code}' http://localhost/webhook/student01/chunks`). Existing accounts had only 00 — setup adds 01–05 without touching 00.
- [ ] **Step 5: Run `./run-tests.sh`** — all suites PASS.
- [ ] **Step 6: Commit** — `docs: RAG workflows in parent spec and README instructor guide`
