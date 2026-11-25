// Scores one golden question from what "02 Chat" returned (deterministic parts only).
//   hit          the top-ranked chunk (highest score) comes from the expected file and contains
//                the answer marker (hit@1)
//   keywords_ok  every expected keyword appears in the answer
//   noise        characters of known boilerplate in the retrieved chunks
// Case and whitespace are ignored when matching.
// @include boilerplate.js
const norm = (s) => String(s ?? "").toLowerCase().replace(/\s+/g, "");
return $input.all().map(({ json: q }) => {
  const sources = q.sources ?? [];
  const top = sources.reduce((best, s) => (best && best.score >= s.score ? best : s), null);
  const hit = q.answer_marker
    ? Boolean(top && top.source === q.source_file && norm(top.text).includes(norm(q.answer_marker)))
    : null;
  const keywords = q.expected_keywords ?? [];
  const keywords_ok = keywords.length ? keywords.every((k) => norm(q.answer).includes(norm(k))) : null;
  return { json: { ...q, hit, keywords_ok,
    context_chars: sources.reduce((n, s) => n + s.text.length, 0),
    noise_chars: sources.reduce((n, s) => n + boilerplateChars(s.text), 0) } };
});
