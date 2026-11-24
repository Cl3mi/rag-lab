// Combines the per-question scores and the judge's verdicts into one evaluation run.
// Input: the judge's raw chat completions, in the order of "Score question" (same count).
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

const judged = $input.all();
const scored = $("Score question").all();
if (judged.length !== scored.length) {
  throw new Error(`Judge returned ${judged.length} replies for ${scored.length} scored questions`);
}

const details = scored.map(({ json: q }, i) => {
  const verdict = parseJudge(judged[i].json.choices?.[0]?.message?.content);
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
