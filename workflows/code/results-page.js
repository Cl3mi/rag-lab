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

const METRICS = [["hit_rate", "Top-1 hit rate", 1], ["correctness", "Correctness", 1], ["faithfulness", "Faithfulness", 1], ["context_noise", "Context noise", -1]];
const baseline = runs[runs.length - 1];
const cell = (run, [key, , dir]) => {
  const diff = (run[key] - baseline[key]) * dir;
  const cls = run === baseline || Math.abs(diff) < 0.005 ? "" : diff > 0 ? "better" : "worse";
  return `<td class="${cls}">${pct(run[key])}</td>`;
};
let body = `<p class="legend"><b>Top-1 hit rate</b>: the best-ranked chunk is the one with the answer (questions with an answer in the documents). <b>Correctness</b>: the answer contains the expected facts (q09: says the documents don't cover it). <b>Faithfulness</b>: everything in the answer is backed by the retrieved chunks (LLM judge). <b>Context noise</b>: share of boilerplate in the retrieved chunks (lower is better). Colours compare with the first run.</p>`;
body += `<h2>Runs</h2><table><tr><th>Label</th><th>Time</th>${METRICS.map((m) => `<th>${m[1]}</th>`).join("")}</tr>`;
for (const run of runs) {
  body += `<tr><td>${escapeHtml(run.label)}</td><td>${escapeHtml(new Date(run.run_at).toLocaleString("de-AT", { timeZone: "Europe/Vienna" }))}</td>${METRICS.map((m) => cell(run, m)).join("")}</tr>`;
}
body += `</table>`;
const latest = runs[0];
const mark = (v) => (v === null ? "–" : v ? "✓" : "✗");
body += `<h2>Latest run: ${escapeHtml(latest.label)}</h2><table><tr><th>#</th><th>Question</th><th>Top-1 hit</th><th>Correct</th><th>Faithful</th><th>Answer</th><th>Top source</th></tr>`;
for (const d of JSON.parse(latest.details || "[]")) {
  body += `<tr><td>${escapeHtml(d.id)}</td><td>${escapeHtml(d.question)}</td><td>${mark(d.hit)}</td><td>${mark(d.correct)}</td><td>${mark(d.faithful)}</td><td>${escapeHtml(d.answer)}</td><td>${escapeHtml(d.top_source ?? "–")}${d.top_score != null ? ` (${Number(d.top_score).toFixed(2)})` : ""}</td></tr>`;
}
return page(body + `</table>`);
