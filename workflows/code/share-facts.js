// Turns the sheet rows into one fact list for the agent. Fails loudly: an empty or reshaped sheet must not
// silently make the model answer "Das weiß ich nicht." to everything.
const FILE = '/lab/share/Mitarbeiter-Fakten.xlsx';
const cell = (v) => (v === null || v === undefined ? '' : String(v).trim());
const lines = $input.all()
  .map((item) => [cell(item.json.Thema), cell(item.json.Fakt)])
  .filter(([, fakt]) => fakt)
  .map(([thema, fakt]) => `- ${thema ? thema + ': ' : ''}${fakt}`);
if (!lines.length) {
  throw new Error(`${FILE} enthält keine Zeile mit einem Fakt. Erwartet werden die Spalten "Thema" und "Fakt".`);
}
return [{ json: { question: $('Question').first().json.question, facts: lines.join('\n') } }];
