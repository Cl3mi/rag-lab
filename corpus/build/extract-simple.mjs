// Runs inside the n8n container: PDF on stdin -> {"pages": [...], "producer": ...} on stdout.
// Uses n8n's own pdfjs and the same line joining as the "Extract from File" node
// (n8n-nodes-base dist/utils/binary.js, parseText).
import { createRequire } from "node:module";
import { realpathSync } from "node:fs";

const base = realpathSync("/usr/local/lib/node_modules/n8n/node_modules/n8n-nodes-base");
const req = createRequire(`${base}/package.json`);

if (typeof globalThis.DOMMatrix === "undefined") {
  const mod = await import(req.resolve("@thednp/dommatrix"));
  globalThis.DOMMatrix = mod.default?.default ?? mod.default;
}
const { getDocument } = await import(req.resolve("pdfjs-dist/legacy/build/pdf.mjs"));

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const doc = await getDocument({ data: new Uint8Array(Buffer.concat(chunks)), verbosity: 0 }).promise;

const parseText = (textContent) => {
  let lastY = undefined;
  const text = [];
  for (const item of textContent.items) {
    if ("str" in item) {
      if (lastY == item.transform[5] || !lastY) text.push(item.str);
      else text.push(`\n${item.str}`);
      lastY = item.transform[5];
    }
  }
  return text.join("");
};

const pages = [];
for (let i = 1; i <= doc.numPages; i++) {
  const page = await doc.getPage(i);
  pages.push(parseText(await page.getTextContent()));
}
const { info } = await doc.getMetadata().catch(() => ({ info: {} }));
process.stdout.write(JSON.stringify({ pages, producer: info?.Producer ?? null }));
