import { test } from "node:test";
import assert from "node:assert/strict";
import { fixture, loadCode, runCode } from "./harness.mjs";

const helpers = new Function(loadCode("boilerplate.js") + "\nreturn { boilerplateRanges, boilerplateChars, markBoilerplate, escapeHtml };")();
const rows = (points) => points.map((p) => ({ content: p.payload.content, metadata: p.payload.metadata }));

test("boilerplate patterns find all known furniture in the simple extractions", () => {
  const hb = fixture("Mitarbeiterhandbuch_2025.pdf.simple.txt");
  const it = fixture("IT-Leitfaden_2025.pdf.simple.txt");
  const covered = (text, phrase) => {
    const at = text.indexOf(phrase);
    return helpers.boilerplateRanges(text).some(([s, e]) => s <= at && at + phrase.length <= e);
  };
  for (const p of ["MCIT Consulting GmbH · Mitarbeiterhandbuch · INTERN – VERTRAULICH", "Seite 1 von 3",
                   "Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt."]) assert.ok(covered(hb, p), p);
  for (const p of ["IT-Leitfaden – Export aus WikiPro 4.2 – 03.02.2025 09:10", "- 1 -"]) assert.ok(covered(it, p), p);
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
    { id: 1, payload: { content: "Seite 1 von 3\nHome-Office", metadata: { source: "Mitarbeiterhandbuch_2025.pdf", loc: { lines: { from: 1 } } } } },
    { id: 2, payload: { content: "Passwörter <b>", metadata: { source: "IT-Leitfaden_2025.pdf" } } },
  ];
  const [out] = await runCode("chunks-page.js", rows(points));
  assert.match(out.html, /<h2[^>]*>IT-Leitfaden_2025\.pdf/);
  assert.match(out.html, /<mark>Seite 1 von 3<\/mark>/);
  assert.match(out.html, /Passwörter &lt;b&gt;/);
  assert.match(out.html, /2 chunks/);
});

test("chunk inspector: per-document counts (singular/plural) and boilerplate share", async () => {
  const meta = (source, from) => ({ source, loc: { lines: { from } } });
  const points = [
    { id: 1, payload: { content: "aaaa", metadata: meta("A.pdf", 1) } },
    { id: 2, payload: { content: "bbbb", metadata: meta("A.pdf", 5) } },
    { id: 3, payload: { content: "Seite 1 von 3" + "xxxxxxxxxxxxx", metadata: meta("B.pdf", 1) } },
  ];
  const [out] = await runCode("chunks-page.js", rows(points));
  assert.match(out.html, /<h2[^>]*>A\.pdf <small>2 chunks · 0 % boilerplate<\/small>/);
  assert.match(out.html, /<h2[^>]*>B\.pdf <small>1 chunk · 50 % boilerplate<\/small>/);
  assert.match(out.html, /3 chunks in 2 documents/);
  const [one] = await runCode("chunks-page.js", rows(points.slice(2)));
  assert.match(one.html, /1 chunk in 1 document ·/);
});

test("chunk inspector empty state", async () => {
  const [out] = await runCode("chunks-page.js", [{ error: 'relation "vec_x" does not exist' }]);
  assert.match(out.html, /No chunks yet/);
});

test("retrieved chunks: no rows (empty or missing table) give one empty item so the chat still answers", async () => {
  assert.deepEqual(await runCode("retrieved-chunks.js", [{}]), [{}]);
  assert.deepEqual(await runCode("retrieved-chunks.js", [{ error: 'relation "vec_x" does not exist' }]), [{}]);
});

test("retrieved chunks: one item per row", async () => {
  const out = await runCode("retrieved-chunks.js", [
    { content: "T1", metadata: { source: "A.pdf" }, score: 0.71 },
    { content: "T2", metadata: { source: "B.pdf" }, score: "0.42" }]);
  assert.deepEqual(out, [{ source: "A.pdf", score: 0.71, text: "T1" }, { source: "B.pdf", score: 0.42, text: "T2" }]);
});

// --- Clippy: the dismissable mascot that nudges the next step in the RAG loop ---

test("clippy appears on the chunk inspector with a paperclip and context tips", async () => {
  // empty collection -> steer to indexing
  const [empty] = await runCode("chunks-page.js", [{ error: 'relation "vec_x" does not exist' }]);
  assert.match(empty.html, /class="clippy"/);
  assert.match(empty.html, /class="clippy-pin"/);          // the SVG paperclip mascot
  assert.match(empty.html, /haven't indexed yet.*01 Index documents/s);

  // clean index -> steer to Evaluate
  const clean = [{ id: 1, payload: { content: "Home-Office bis zu 3 Tage.", metadata: { source: "A.pdf", loc: { lines: { from: 1 } } } } }];
  const [ok] = await runCode("chunks-page.js", rows(clean));
  assert.match(ok.html, /indexed <b>1 chunks<\/b> across <b>1 documents<\/b>/);
  assert.match(ok.html, /04 Evaluate/);

  // a document heavy in boilerplate -> steer to Remove boilerplate
  const noisy = [{ id: 1, payload: { content: "Seite 1 von 3" + "x".repeat(6), metadata: { source: "Noisy.pdf", loc: { lines: { from: 1 } } } } }];
  const [bad] = await runCode("chunks-page.js", rows(noisy));
  assert.match(bad.html, /<b>Noisy\.pdf<\/b> is \d+% boilerplate/);
  assert.match(bad.html, /Remove boilerplate/);
});

test("clippy appears on the results page and compares runs", async () => {
  const [empty] = await runCode("results-page.js", [{}]);
  assert.match(empty.html, /class="clippy"/);
  assert.match(empty.html, /no runs yet.*04 Evaluate/s);

  const run = (label, run_at, hit) => ({ label, run_at, hit_rate: hit, correctness: 0.5, faithfulness: 0.5, context_noise: 0.1, details: "[]" });
  const [one] = await runCode("results-page.js", [run("baseline", "2026-01-01", 0.5)]);
  assert.match(one.html, /one run \(<b>baseline<\/b>\)/);
  assert.match(one.html, /Score threshold/);

  // newest first in the page; baseline is the oldest. hit rate 50% -> 80% = improvement
  const [up] = await runCode("results-page.js", [run("tuned", "2026-01-02", 0.8), run("baseline", "2026-01-01", 0.5)]);
  assert.match(up.html, /climbed from 50 % to 80 %/);

  const [down] = await runCode("results-page.js", [run("tuned", "2026-01-02", 0.3), run("baseline", "2026-01-01", 0.5)]);
  assert.match(down.html, /slipped from 50 % to 30 %/);
});
