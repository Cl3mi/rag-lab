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
