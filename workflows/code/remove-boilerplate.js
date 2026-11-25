// Remove boilerplate: headers, footers and running heads repeat on every page and end up in
// the chunks. Generic rule, nothing document-specific: within one document, a line of at least
// MIN_LENGTH characters that occurs MIN_REPEATS times or more is page furniture, and so are
// page-number lines. Runs before the format fix, which would merge these lines into the text.
const MIN_REPEATS = 2;   // the shortest document has 2 pages
const MIN_LENGTH = 20;   // short lines such as "30 €" legitimately repeat in tables
const PAGE_NUMBER = /^\s*(Seite\s+\d+\s+von\s+\d+|-\s*\d+\s*-)\s*$/i;

function removeBoilerplate(text) {
  const lines = text.split("\n");
  const counts = new Map();
  for (const line of lines) {
    const key = line.trim();
    if (key.length >= MIN_LENGTH) counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const isBoilerplate = (line) => PAGE_NUMBER.test(line) || (counts.get(line.trim()) ?? 0) >= MIN_REPEATS;
  return lines.filter((line) => !isBoilerplate(line)).join("\n").replace(/\n{3,}/g, "\n\n");
}

return $input.all().map((item) => ({ json: { ...item.json, text: removeBoilerplate(item.json.text) } }));
