import { test } from "node:test";
import assert from "node:assert/strict";
import { fixture, runCode } from "./harness.mjs";

const PDFS = ["Mitarbeiterhandbuch_2025.pdf", "Reisekosten-Richtlinie_2025.pdf", "Reisekosten-Richtlinie_2023.pdf", "IT-Leitfaden_2025.pdf"];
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
    "Mitarbeiterhandbuch_2025.pdf": ["bis zu 3 Tage pro Woche", "bis 9:00 Uhr"],
    "IT-Leitfaden_2025.pdf": ["Bereitschaftshotline", "Ticketportal"],
    "Reisekosten-Richtlinie_2025.pdf": ["Deutschland", "Gepäckaufbewahrung"],
  };
  for (const [pdf, keep] of Object.entries(checks)) {
    const [out] = await runCode("remove-boilerplate.js", [item(fixture(`${pdf}.simple.txt`), pdf)]);
    assert.doesNotMatch(out.text, /INTERN – VERTRAULICH|Seite \d+ von \d+|Export aus WikiPro|^- \d+ -$|ausschließlich für den internen Gebrauch/m, pdf);
    for (const k of keep) assert.ok(out.text.includes(k), `${pdf} lost "${k}"`);
  }
});

test("workflow order: remove boilerplate, then format fix, on every real simple extraction", async () => {
  const keep = {
    "Mitarbeiterhandbuch_2025.pdf": ["bis zu 3 Tage pro Woche"],
    "IT-Leitfaden_2025.pdf": ["mindestens 14 Zeichen", "Außerhalb der Bürozeiten", "Passwörter"],
  };
  for (const pdf of PDFS) {
    const [clean] = await runCode("remove-boilerplate.js", [item(fixture(`${pdf}.simple.txt`), pdf)]);
    const [out] = await runCode("format-fix.js", [{ json: clean }]);
    assert.doesNotMatch(out.text, /INTERN – VERTRAULICH|Seite \d+ von \d+|Export aus WikiPro/, pdf);
    for (const k of keep[pdf] ?? []) assert.ok(out.text.includes(k), `${pdf} lost "${k}"`);
  }
});

test("remove boilerplate keeps short repeated lines (table cells)", async () => {
  const text = "30 €\nEin langer einmaliger Satz im Fließtext.\n30 €";
  const [out] = await runCode("remove-boilerplate.js", [item(text)]);
  assert.equal(out.text, text);
});

const ROWS = () => JSON.parse(fixture("Projekt-Wissensdatenbank.rows.json"));
const READ_FILES = { "Read files": [{ json: {}, binary: { data: { fileName: "Projekt-Wissensdatenbank.xlsx" } } },
                                    { json: {}, binary: { data: { fileName: "IT-Leitfaden_2025.pdf" } } }] };

test("pick text takes Docling markdown or the extracted text", async () => {
  const out = await runCode("pick-text.js", [
    { json: { status: "success", document: { filename: "A.pdf", md_content: "# A" } } },
    { json: { text: "plain" }, binary: { data: { fileName: "B.pdf" } } },
  ]);
  assert.deepEqual(out, [{ text: "# A", source: "A.pdf", type: "pdf" }, { text: "plain", source: "B.pdf", type: "pdf" }]);
});

test("pick text fails clearly when Docling returned no Markdown", async () => {
  await assert.rejects(
    runCode("pick-text.js", [{ json: { status: "failure", document: { filename: "A.pdf" } } }]),
    { message: "Docling could not convert A.pdf (status: failure)" });
  await assert.rejects(
    runCode("pick-text.js", [{ json: { document: { md_content: null } } }]),
    { message: "Docling could not convert a file (status: unknown)" });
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
