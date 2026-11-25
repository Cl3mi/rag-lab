// Turns Qdrant's search response into one item per retrieved chunk: {source, score, text}.
// No hits: one empty item, so the chat still reaches "Build prompt" (which ignores items
// without text) and "Answer".
const hits = $input.first().json.result ?? [];
if (hits.length === 0) return [{ json: {} }];
return hits.map((hit) => ({
  json: { source: hit.payload?.metadata?.source ?? "(unknown)", score: hit.score, text: hit.payload?.content ?? "" },
}));
