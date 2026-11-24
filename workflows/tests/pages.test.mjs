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
