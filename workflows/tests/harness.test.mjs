import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import path from "node:path";
import { CODE_DIR, loadCode, runCode } from "./harness.mjs";

test("includes are resolved and code runs with $input and $", async () => {
  mkdirSync(CODE_DIR, { recursive: true });
  const a = path.join(CODE_DIR, "zz-test-a.js"), b = path.join(CODE_DIR, "zz-test-b.js");
  writeFileSync(b, "const TWO = 2;");
  writeFileSync(a, "// @include zz-test-b.js\nreturn $input.all().map(i => ({ json: { v: i.json.v * TWO, n: $('Other').first().json.n } }));");
  try {
    assert.match(loadCode("zz-test-a.js"), /const TWO = 2;/);
    assert.deepEqual(await runCode("zz-test-a.js", [{ v: 1 }, { v: 3 }], { Other: [{ n: "x" }] }),
      [{ v: 2, n: "x" }, { v: 6, n: "x" }]);
  } finally {
    rmSync(a); rmSync(b);
  }
});
