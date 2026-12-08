import { test } from "node:test";
import assert from "node:assert/strict";
import { runCode } from "./harness.mjs";

const FILE = "/lab/share/Mitarbeiter-Fakten.xlsx";
const asked = { Question: [{ question: "Wie viele Mitarbeitende?" }] };
const facts = (rows) => runCode("share-facts.js", rows, asked);

test("question: the typed chat question wins", async () => {
  const [out] = await runCode("share-question.js", [{ chatInput: "  Wo ist der Hauptsitz?  " }]);
  assert.equal(out.question, "Wo ist der Hauptsitz?");
});

test("question: a manual run without chat input asks the question only the sheet can answer", async () => {
  for (const input of [{}, { chatInput: "" }, { chatInput: "   " }]) {
    const [out] = await runCode("share-question.js", [input]);
    assert.equal(out.question, "Wie heißt das Firmenmaskottchen?");
  }
});

test("facts: one line per row, with the topic, and the question carried along", async () => {
  const [out] = await facts([{ Thema: "Gründung", Fakt: "2009 gegründet" }]);
  assert.equal(out.facts, "- Gründung: 2009 gegründet");
  assert.equal(out.question, "Wie viele Mitarbeitende?");
});

test("facts: five rows give five lines in sheet order", async () => {
  const rows = [1, 2, 3, 4, 5].map((n) => ({ Thema: `T${n}`, Fakt: `F${n}` }));
  const [out] = await facts(rows);
  assert.deepEqual(out.facts.split("\n"), ["- T1: F1", "- T2: F2", "- T3: F3", "- T4: F4", "- T5: F5"]);
});

test("facts: rows without a fact are dropped, a missing topic is fine", async () => {
  const [out] = await facts([{ Thema: "Leer", Fakt: "" }, { Thema: "", Fakt: "Nur Fakt" }, { Fakt: null }]);
  assert.equal(out.facts, "- Nur Fakt");
});

test("facts: numbers and dates in cells become text", async () => {
  const [out] = await facts([{ Thema: "Mitarbeitende", Fakt: 120 }]);
  assert.equal(out.facts, "- Mitarbeitende: 120");
});

test("facts: an empty or reshaped sheet fails loudly and names the file and the columns", async () => {
  for (const rows of [[], [{ Thema: "x" }], [{ Spalte1: "a", Spalte2: "b" }]]) {
    await assert.rejects(() => facts(rows), (e) => e.message.includes(FILE) && e.message.includes("Thema") && e.message.includes("Fakt"));
  }
});
