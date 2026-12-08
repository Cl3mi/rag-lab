// Turns the pgvector search rows into one item per retrieved chunk: {source, score, text}.
// No rows (empty table, or a missing table, which arrives as one error item): one empty item, so the chat
// still reaches "Build prompt" (which ignores items without text) and "Answer".
const rows = $input.all().map((i) => i.json).filter((r) => r.content !== undefined);
if (rows.length === 0) return [{ json: {} }];
return rows.map((r) => ({
  json: { source: r.metadata?.source ?? "(unknown)", score: Number(r.score), text: r.content },
}));
