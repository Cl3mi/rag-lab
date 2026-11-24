// Builds the request for the LLM judge: is every statement in the answer supported by the
// retrieved chunks, and did the answer say that the documents do not contain the information?
const SYSTEM = "Du bewertest Antworten eines RAG-Systems. Antworte ausschließlich mit JSON: " +
  '{"supported": true|false, "abstained": true|false}. ' +
  "supported = jede Aussage der Antwort ist durch den Kontext belegt (eine Antwort, die nur sagt, " +
  "dass die Information fehlt, gilt als belegt). abstained = die Antwort sagt, dass die Dokumente " +
  "die Information nicht enthalten.";
return $input.all().map(({ json: q }) => {
  const context = (q.sources ?? []).map((s, i) => `[${i + 1}] (${s.source})\n${s.text}`).join("\n\n") || "(kein Kontext)";
  return { json: { temperature: 0, messages: [
    { role: "system", content: SYSTEM },
    { role: "user", content: `Kontext:\n${context}\n\nFrage: ${q.question}\n\nAntwort:\n${q.answer}` },
  ] } };
});
