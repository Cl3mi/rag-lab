// Sheet to text: what a generic loader does with a spreadsheet — the whole sheet becomes one
// text, one line per row, which the splitter later cuts anywhere. If "Rows as records" is on,
// the rows are already self-contained texts and pass through unchanged.
const items = $input.all();
if (items.every((i) => i.json.record === true)) return items;

const source = $("Read files").all().map((i) => i.binary?.data?.fileName).find((n) => /\.xlsx$/i.test(n ?? ""));
const columns = [];
for (const { json } of items) for (const key of Object.keys(json)) if (!columns.includes(key)) columns.push(key);
// Line breaks inside a cell ("Lösung" has several lines) would add lines, so they become spaces.
const cell = (value) => String(value ?? "").replace(/\s*\n\s*/g, " ");
const lines = [columns.join(";"), ...items.map(({ json }) => columns.map((c) => cell(json[c])).join(";"))];
return [{ json: { text: lines.join("\n"), source, type: "xlsx" } }];
