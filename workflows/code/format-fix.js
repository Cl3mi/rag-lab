// Format fix: some PDF generators break lines inside paragraphs and split words with a hyphen
// ("Pass-" / "wörter"). Rejoin those words, then join the lines of a paragraph with spaces.
// Markdown structure (table rows, list items, headings) keeps its line breaks.
// Keep in sync with corpus/build/format_fix.py.
const HYPHENATED = /([a-zäöüß])-[ \t]*\n[ \t]*([a-zäöüß])/g;
const STRUCTURE = /^[ \t]*(\||#|[-*] |\d+\. )/;
const joinable = (line) => line.trim() !== "" && !STRUCTURE.test(line);

function fixFormat(text) {
  const lines = text.replace(HYPHENATED, "$1$2").split("\n");
  let out = lines[0];
  for (let i = 1; i < lines.length; i++) {
    if (joinable(lines[i - 1]) && joinable(lines[i])) out = out.replace(/[ \t]+$/, "") + " " + lines[i].replace(/^[ \t]+/, "");
    else out += "\n" + lines[i];
  }
  return out;
}

return $input.all().map((item) => ({ json: { ...item.json, text: fixFormat(item.json.text) } }));
