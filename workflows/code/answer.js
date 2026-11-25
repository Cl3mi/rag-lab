// The answer for the chat window ("output") with the sources it was based on, plus the same
// data as fields for "04 Evaluate".
const { question, sources } = $("Build prompt").first().json;
const answer = $input.first().json.choices?.[0]?.message?.content ?? "";
const preview = (t) => (t.length > 300 ? t.slice(0, 300) + "…" : t).replace(/\s+/g, " ");
const list = sources.map((s, i) => `${i + 1}. ${s.source} · Score ${s.score.toFixed(2)} · ${preview(s.text)}`).join("\n");
return [{ json: { output: `${answer}\n\n📎 Quellen\n${list || "(keine)"}`, question, answer, sources } }];
