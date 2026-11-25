// Runs inside the n8n container: XLSX on stdin -> rows JSON on stdout, exactly as
// n8n's "Extract from File" (XLSX) produces them: sheet_to_json with default options
// (first row = header, empty cells omitted).
import { createRequire } from "node:module";
import { realpathSync } from "node:fs";

const base = realpathSync("/usr/local/lib/node_modules/n8n/node_modules/n8n-nodes-base");
const req = createRequire(`${base}/package.json`);
const XLSX = req("@e965/xlsx");

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const workbook = XLSX.read(Buffer.concat(chunks), { type: "buffer" });
const sheet = workbook.Sheets[workbook.SheetNames[0]];
process.stdout.write(JSON.stringify(XLSX.utils.sheet_to_json(sheet, {})));
