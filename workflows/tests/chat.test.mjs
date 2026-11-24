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

test("answer without sources says (keine)", async () => {
  const prompt = { question: "Q", sources: [] };
  const [out] = await runCode("answer.js", [{ choices: [{ message: { content: "Weiß ich nicht." } }] }], { "Build prompt": [prompt] });
  assert.match(out.output, /📎 Quellen\n\(keine\)$/);
});
