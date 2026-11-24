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
