// Builds the prompt from the retrieved chunks. The system prompt here is the naive one;
// "Strict prompt" (off at the start) replaces it.
const question = $("Question").first().json.question;
const sources = $input.all().map((i) => i.json).filter((c) => typeof c.text === "string");
const context = sources.length
  ? sources.map((c, i) => `[${i + 1}] (${c.source})\n${c.text}`).join("\n\n")
  : "(kein Kontext gefunden)";
return [{ json: {
  question,
  sources,
  system_prompt: "Beantworte die Frage anhand des Kontexts.",
  user_prompt: `Kontext:\n${context}\n\nFrage: ${question}`,
} }];
