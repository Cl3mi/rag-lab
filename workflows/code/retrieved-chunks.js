// Turns Qdrant's search response into one item per retrieved chunk: {source, score, text}.
return ($input.first().json.result ?? []).map((hit) => ({
  json: { source: hit.payload?.metadata?.source ?? "(unknown)", score: hit.score, text: hit.payload?.content ?? "" },
}));
