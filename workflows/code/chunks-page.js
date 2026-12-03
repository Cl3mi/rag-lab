// Chunk inspector: shows what is really stored in the vector database, per document and per
// chunk. Known boilerplate is highlighted, because it ends up in the context of every answer.
// @include boilerplate.js
// @include clippy.js
// One item per stored chunk ({content, metadata}); a missing table arrives as one error item and means "no chunks".
const points = $input.all().map((i) => i.json).filter((r) => r.content !== undefined)
  .map((r) => ({ payload: { content: r.content, metadata: r.metadata } }));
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
  return page(`<p class="meta">No chunks yet: run <b>01 Index documents</b>, then reload this page.</p>`
    + clippy(`It looks like you haven't indexed yet. Run <b>01 Index documents</b>, then reload this page.`));
}

const bySource = new Map();
for (const p of points) {
  const source = p.payload?.metadata?.source ?? "(unknown)";
  if (!bySource.has(source)) bySource.set(source, []);
  bySource.get(source).push(p);
}
const text = (p) => p.payload?.content ?? "";
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const line = (p) => p.payload?.metadata?.loc?.lines?.from ?? 0;
let body = `<p class="meta">${plural(points.length, "chunk")} in ${plural(bySource.size, "document")} · <mark>red</mark> = known boilerplate (header, footer, page numbers) · ${new Date().toLocaleString("de-AT", { timeZone: "Europe/Vienna" })}</p>`;
let worst = { source: null, pct: 0 };
for (const source of [...bySource.keys()].sort()) {
  const chunks = bySource.get(source).sort((a, b) => line(a) - line(b));
  const total = chunks.reduce((n, p) => n + text(p).length, 0);
  const noise = chunks.reduce((n, p) => n + boilerplateChars(text(p)), 0);
  const bp = total ? Math.round((100 * noise) / total) : 0;
  if (bp > worst.pct) worst = { source, pct: bp };
  body += `<h2>${escapeHtml(source)} <small>${plural(chunks.length, "chunk")} · ${bp} % boilerplate</small></h2>`;
  chunks.forEach((p, i) => {
    body += `<div class="chunk"><span class="n">#${i + 1} · ${text(p).length} characters</span>${markBoilerplate(text(p))}</div>`;
  });
}
// Steer the next step: clean the context if a document is noisy, otherwise go score the setup.
const tip = worst.pct >= 15
  ? `It looks like <b>${escapeHtml(worst.source)}</b> is ${worst.pct}% boilerplate — that noise lands in every answer. Try <b>Remove boilerplate</b> in 01, then re-index.`
  : `It looks like you indexed <b>${points.length} chunks</b> across <b>${bySource.size} documents</b>. Next: run <b>04 Evaluate</b> to score it, then open <b>Results</b>.`;
return page(body + clippy(tip));
