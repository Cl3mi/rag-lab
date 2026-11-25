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

test("score: hit means the TOP-ranked chunk is the answer chunk (hit@1)", async () => {
  const [oldFirst, rightFirst] = await runCode("score-question.js", [
    q({ sources: [src("Old.pdf", "bis zu 3 Tage pro Woche", 0.64), src("A.pdf", "bis zu 3 Tage pro Woche", 0.63)] }),
    q({ sources: [src("B.pdf", "nichts", 0.5), src("A.pdf", "bis zu 3 Tage pro Woche", 0.6)] }),
  ]);
  assert.equal(oldFirst.hit, false);
  assert.equal(rightFirst.hit, true);   // ranked by score, not by position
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
  const reply = (content, extra = {}) => ({ choices: [{ message: { content } }], ...extra });
  const scored = [
    { ...q(), hit: true, keywords_ok: true, context_chars: 100, noise_chars: 20 },
    { ...q({ id: "q02" }), hit: false, keywords_ok: false, context_chars: 100, noise_chars: 0 },
    { ...q({ id: "q09", answer_marker: null }), hit: null, keywords_ok: null, context_chars: 0, noise_chars: 0 },
  ];
  const judged = [
    reply('{"supported": true, "abstained": false}', { id: "chatcmpl-x" }),
    reply("kein json"),
    reply('```json\n{"supported": true, "abstained": true}\n```'),
  ];
  const [run] = await runCode("summarise-run.js", judged, { "Run label": [{ label: "naive" }], "Score question": scored });
  assert.equal(run.label, "naive");
  assert.equal(run.hit_rate, 0.5);            // q01 yes, q02 no
  assert.equal(run.correctness, 2 / 3);       // q01 keywords, q09 abstained
  assert.equal(run.faithfulness, 2 / 3);      // q02 judge reply unparseable
  assert.equal(run.context_noise, 0.1);       // 20 / 200
  const details = JSON.parse(run.details);
  assert.deepEqual(details.map((d) => d.id), ["q01", "q02", "q09"]);  // not the judge's chatcmpl id
  assert.equal(details[1].faithful, false);
  assert.match(details[1].judge_error, /not JSON/);
  assert.ok(!Number.isNaN(Date.parse(run.run_at)));
});

test("summarise: q09 with an unparseable judge reply is neither correct nor faithful", async () => {
  const scored = [{ ...q({ id: "q09", answer_marker: null }), hit: null, keywords_ok: null, context_chars: 0, noise_chars: 0 }];
  const [run] = await runCode("summarise-run.js", [{ choices: [{ message: { content: "??" } }] }],
    { "Run label": [{ label: "x" }], "Score question": scored });
  const [d] = JSON.parse(run.details);
  assert.equal(d.correct, false);
  assert.equal(d.faithful, false);
});

test("summarise: mismatching counts of scored questions and judge replies throw", async () => {
  const scored = [{ ...q(), hit: true, keywords_ok: true, context_chars: 1, noise_chars: 0 }, { ...q({ id: "q02" }), hit: true, keywords_ok: true, context_chars: 1, noise_chars: 0 }];
  await assert.rejects(
    runCode("summarise-run.js", [{ choices: [] }], { "Run label": [{ label: "x" }], "Score question": scored }),
    /2.*1|1.*2/);
});

test("results page: history newest first, per-question table of the latest run, baseline = oldest, empty state", async () => {
  const row = (label, at, m) => ({ label, run_at: at, hit_rate: m[0], correctness: m[1], faithfulness: m[2], context_noise: m[3],
    details: JSON.stringify([{ id: "q01", question: "Wie <viele>?", hit: true, correct: true, faithful: true, answer: "3", top_source: "A.pdf", top_score: 0.8 }]) });
  // oldest first here; the page must still pick the oldest run as baseline
  const [page] = await runCode("results-page.js", [
    row("naive", "2026-12-01T09:00:00Z", [0.3, 0.6, 0.5, 0.4]),
    row("+boilerplate", "2026-12-01T10:00:00Z", [0.8, 0.2, 0.5, 0.1])]);
  assert.ok(page.html.indexOf("+boilerplate") < page.html.indexOf("naive"));
  assert.match(page.html, /Wie &lt;viele&gt;\?/);
  assert.match(page.html, /<td class="">30 %<\/td>/);          // baseline row is the oldest run, never coloured
  assert.match(page.html, /<td class="">60 %<\/td>/);
  assert.match(page.html, /<td class="better">80 %<\/td>/);    // hit rate up
  assert.match(page.html, /<td class="worse">20 %<\/td>/);     // correctness down
  assert.match(page.html, /<td class="better">10 %<\/td>/);    // context noise down = better
  assert.doesNotMatch(page.html, /class="(better|worse)">50 %/); // faithfulness unchanged
  const [empty] = await runCode("results-page.js", [{}]);
  assert.match(empty.html, /No runs yet/);
});
