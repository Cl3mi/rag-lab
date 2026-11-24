// Chunk inspector: shows what is really stored in the vector database, per document and per
// chunk. Known boilerplate is highlighted, because it ends up in the context of every answer.
// @include boilerplate.js
const response = $input.first().json;
const points = response.result?.points ?? [];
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
  return page(`<p class="meta">No chunks yet: run <b>01 Index documents</b>, then reload this page.</p>`);
}

const bySource = new Map();
for (const p of points) {
  const source = p.payload?.metadata?.source ?? "(unknown)";
  if (!bySource.has(source)) bySource.set(source, []);
  bySource.get(source).push(p);
}
const line = (p) => p.payload?.metadata?.loc?.lines?.from ?? 0;
let body = `<p class="meta">${points.length} chunks in ${bySource.size} documents · <mark>red</mark> = known boilerplate (header, footer, page numbers) · ${new Date().toLocaleString("de-AT")}</p>`;
for (const source of [...bySource.keys()].sort()) {
  const chunks = bySource.get(source).sort((a, b) => line(a) - line(b));
  const total = chunks.reduce((n, p) => n + (p.payload.content ?? "").length, 0);
  const noise = chunks.reduce((n, p) => n + boilerplateChars(p.payload.content ?? ""), 0);
  body += `<h2>${escapeHtml(source)} <small>${chunks.length} chunks · ${total ? Math.round((100 * noise) / total) : 0} % boilerplate</small></h2>`;
  chunks.forEach((p, i) => {
    body += `<div class="chunk"><span class="n">#${i + 1} · ${(p.payload.content ?? "").length} characters</span>${markBoilerplate(p.payload.content ?? "")}</div>`;
  });
}
return page(body);
