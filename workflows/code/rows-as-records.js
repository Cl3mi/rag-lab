// Rows as records: every row becomes one self-contained text ("Thema: … / Problem: … / …").
// The sheet only fills "Thema" in the first row of each group, so it is filled down first.
const source = $("Read files").all().map((i) => i.binary?.data?.fileName).find((n) => /\.xlsx$/i.test(n ?? ""));
const columns = [];
for (const { json } of $input.all()) for (const key of Object.keys(json)) if (!columns.includes(key)) columns.push(key);

let topic = "";
return $input.all().map(({ json: row }) => {
  topic = row.Thema || topic;
  const filled = { ...row, Thema: topic };
  const text = columns.filter((c) => filled[c] !== undefined && filled[c] !== "").map((c) => `${c}: ${filled[c]}`).join("\n");
  return { json: { text, source, type: "xlsx", record: true } };
});
