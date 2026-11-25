// Runs a workflows/code/*.js file the way n8n's Code node ("Run once for all items") does.
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const CODE_DIR = path.join(HERE, "..", "code");
export const FIXTURES = path.join(HERE, "fixtures");

// Same rule as provisioner/lab/templates.py: a line "// @include x.js" is replaced by that file.
export function loadCode(name) {
  const source = readFileSync(path.join(CODE_DIR, name), "utf8");
  return source.replace(/^\/\/ @include (\S+)$/gm, (_, file) => loadCode(file));
}

export function fixture(name) {
  return readFileSync(path.join(FIXTURES, name), "utf8");
}

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const asItems = (list) => list.map((x) => (x && "json" in x ? x : { json: x }));

// items: input items (plain objects or {json, binary}); nodes: {"Node name": [items]} for $("Node name").
export async function runCode(name, items, nodes = {}) {
  const input = asItems(items);
  const $input = { all: () => input, first: () => input[0] };
  const $ = (node) => {
    if (!(node in nodes)) throw new Error(`test did not provide node "${node}"`);
    const list = asItems(nodes[node]);
    return { all: () => list, first: () => list[0] };
  };
  const result = await new AsyncFunction("$input", "$", loadCode(name))($input, $);
  return result.map((item) => item.json);
}
