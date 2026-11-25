# RAG Workflows — Design Spec (sub-project 3)

**Date:** 2026-11-24
**Status:** Approved in brainstorming, pending written-spec review
**Parent spec:** `2026-11-24-n8n-rag-lab-design.md` (replaces its §4 and §5)
**Inputs:** `2026-11-24-document-corpus-design.md` (corpus, golden set, §7 constraints)

## 1. Goal

Each lab account gets a working, deliberately **naive** RAG pipeline in n8n over the MCIT corpus.
Students make it better one fix at a time and watch the effect in two places: what is actually
stored (the chunk inspector) and how well the system answers (the evaluation and its results page).
Students **identify problems and explain why they matter**. They switch on prepared fixes; they do
not engineer them.

Design decisions made in brainstorming:

- **Fixes are deactivated n8n nodes.** A deactivated node passes its input through unchanged.
  Students select the node and press `D`. There is no settings panel and no hidden switch.
- **Evaluation results go to a run history page** backed by a per-account n8n Data Table, so
  students compare runs ("naive", "+boilerplate", …) side by side.
- **The old 2023 document has no fix node.** It is excluded by editing the visible file pattern in
  "Read files", so nothing in the workflow hints at it. The instructor reveals it.

## 2. Verified platform facts (spike on n8n CE 2.48.8, member account)

| Fact | Consequence |
|---|---|
| Data Tables work for members: `POST/GET/DELETE /rest/projects/<personalProjectId>/data-tables[/<id>[/insert|/rows]]`; 5 kB string cells are fine. Deleting rows requires a filter. | Runs are stored in a Data Table. `reset` drops and recreates it instead of deleting rows. |
| Publishing = `POST /rest/workflows/<id>/activate {versionId}`. A webhook path may contain `/` (`tutor02/spike` works); it is live about 1 s after publishing. | Pages live at `/webhook/<account>/chunks` and `/webhook/<account>/results`. |
| Archiving a published workflow works (200) and unpublishes it asynchronously; a DELETE right after the archive returns 409 and succeeds about 1 s later. | `reset` retries the DELETE on 409. |
| Publishing fails if the workflow calls an **unpublished** sub-workflow. | The pages (03, 05) must not call other workflows. |
| A **manual** run calls a sub-workflow's latest **saved draft**, even if it is unpublished; a production (webhook) run uses the **published** version. | 04 Evaluate is run manually and calls 02 Chat, so it measures exactly what the student currently has in Chat. 02 is never published. |
| Manual runs can be started over REST: `POST /rest/workflows/<id>/run {"triggerToStartFrom":{"name":"<trigger>"}}` → `executionId`; poll `GET /rest/executions/<id>`. | `check.sh --rag` drives 01 and 04 without a browser. |
| Node types present: `dataTable`, `executeWorkflow`, `executeWorkflowTrigger`, `webhook`, `respondToWebhook`, `html`, `code`. | No community nodes needed. |

## 3. Workflows per account

| # | Workflow | Trigger | Published |
|---|---|---|---|
| 00 | Connection test | manual | no (exists) |
| 01 | Index documents | manual | no |
| 02 | Chat | Chat trigger + "When called by Evaluate" | no |
| 03 | Chunk inspector | webhook `GET /webhook/<account>/chunks` | yes |
| 04 | Evaluate | manual | no |
| 05 | Results | webhook `GET /webhook/<account>/results` | yes |

Workflow names, node names and sticky notes are in English; the chat answers in German.
Each workflow has a "Links" sticky note with the account's two page URLs.

The pages are unauthenticated. Anyone on the lab network who knows the URL can see an account's
chunks and scores. That is acceptable for a one-day local lab with a fictional corpus.

## 4. 01 Index documents

```
Start ─▶ Clear collection ─▶ Read files ─▶ Switch by type ─┬─ PDF ─▶ Extract text ─▶ [Use Docling]░ ─▶ Pick text ─▶ [Remove boilerplate]░ ─▶ [Format fix]░ ─┐
                                                           └─ XLSX ─▶ Read sheet ─▶ [Rows as records]░ ─▶ Sheet to text ──────────────────────────────────┤
                                                                         Store in Qdrant (◀ Embeddings, ◀ Data loader ◀ Text splitter) ◀────────────────┘
```
░ = deactivated at the start.

| Node | Start | Behaviour |
|---|---|---|
| Clear collection | on | HTTP `DELETE <qdrant>/collections/<collection>` with the Vector DB credential; 404 is ignored. Every index run starts from empty, so re-indexing never duplicates chunks. |
| Read files | on | Read/Write Files from Disk, pattern `/lab/docs/*`. Editing it (e.g. to exclude `*_2023*`) is how the old version is removed. |
| Switch by type | on | Routes on file extension: `.pdf` vs `.xlsx`. |
| Extract text | on | Extract from File (PDF), with the binary kept (`keepSource: both`) so Docling can still read it. This is the extraction the corpus checks verified (§3.2 of the corpus spec). |
| **Use Docling** | off | HTTP POST of the PDF binary to `http://docling:5001/v1/convert/file` (`to_formats=md`, `do_ocr=false`). Its JSON response replaces the item (`document.md_content`, `document.filename`). |
| Pick text | on | Code: takes `document.md_content` if the item came from Docling, else the extracted `text`; sets `source` (file name) and `type`. This node lets Docling be a single toggle. |
| **Remove boilerplate** | off | Code, generic and short enough to read: within one document, a line of 20 or more characters that occurs **2 or more times** is boilerplate (the IT-Leitfaden has only 2 pages); so are page-number lines (`Seite X von Y`, `- n -`). Both are removed. No corpus strings are hard-coded. Runs **before** Format fix, which joins lines and would hide the repeated lines. |
| **Format fix** | off | Code, runs after Remove boilerplate. Rejoins words split at a line end (`Pass-↵wörter` → `Passwörter`; lowercase on both sides, so "Vor- und" survives), then joins single line breaks into spaces. **Leaves Markdown structure alone:** lines that are table rows (`\|…`), list items (`- `, `* `, `1. `) or headings (`#`) keep their line breaks, so the fix is safe after Docling. Mirrors `corpus/build/format_fix.py`. |
| Read sheet | on | Extract from File (XLSX), one item per row with the header as keys. |
| **Rows as records** | off | Code: forward-fills the empty `Thema` cells from the row above, then writes each row as one text: `Thema: …\nProblem: …\nLösung: …\nAnsprechperson: …\nStand: …`, marked `record: true`. |
| Sheet to text | on | Code (run once for all items): if the items are records, pass them through, one document per row. Otherwise do what a generic loader does: join the whole sheet into one CSV-like text, one line per row, which the splitter then cuts anywhere. |
| Text splitter | on | Recursive character splitter, **chunk size 800, overlap 100**, editable. Records are shorter than 800, so each stays one chunk. |
| Data loader | on | Default data loader; metadata `source` = file name, `type` = pdf/xlsx. |
| Embeddings | on | OpenAI embeddings node, credential "Lab AI", model `embed-bge-m3` (`__EMBED_MODEL__`). |
| Store in Qdrant | on | Qdrant vector store, insert mode, credential "Vector DB", collection `__COLLECTION__`. |

Embedding-model trap (kept from the parent spec): the model is set separately in 01 and 02. If they
differ, retrieval breaks (or Qdrant rejects a different vector size), and the sticky note explains why.

The exact LangChain sub-node wiring (loader/splitter as sub-nodes of the Qdrant node) follows n8n's
standard pattern and is fixed in the plan.

## 5. 02 Chat

```
Chat trigger ─────────────┐
When called by Evaluate ──┴▶ Question ─▶ Embed question ─▶ Search (top_k = 5) ─▶ Retrieved chunks ─▶ [Score threshold]░ ─▶ Build prompt ─▶ [Strict prompt]░ ─▶ LLM ─▶ Answer + sources
```

| Node | Start | Behaviour |
|---|---|---|
| Question | on | Normalises both triggers to `{question}`. |
| Embed question | on | HTTP POST `<litellm>/v1/embeddings` with "Lab AI", model `embed-bge-m3` (`__EMBED_MODEL__`). |
| Search | on | HTTP POST `<qdrant>/collections/<collection>/points/search` with "Vector DB", **`limit` (top_k) 5**; a Code node turns the hits into one item per chunk (`source`, `score`, `text`). |
| **Score threshold** | off | Filter: keep chunks with score ≥ **0.55** (calibrated with bge-m3: lowest answer-chunk score 0.570, best q09 chunk 0.512; the margin is small). If nothing is left, the context is empty (the node always outputs data, so the chain continues). |
| Build prompt | on | Code: one item with the question, the chunks and the naive system prompt "Beantworte die Frage anhand des Kontexts." plus the numbered context. |
| **Strict prompt** | off | Set node: overwrites the system prompt with "Antworte ausschließlich anhand des Kontexts. Steht die Antwort nicht im Kontext, sage, dass die Dokumente dazu keine Information enthalten. Nenne das Quelldokument." |
| LLM | on | HTTP POST `<litellm>/v1/chat/completions` with "Lab AI", model `uni-gpt` (`__CHAT_MODEL__`), temperature 0.2. Plain HTTP like the embedding call, so students see the exact request. |
| Answer + sources | on | Returns `output` (the chat reply: answer, then a "📎 Quellen" block with one line per chunk: document, score, first 300 characters) plus the structured fields `answer` and `sources[]` (`source`, `score`, `text`) for Evaluate. |

Students must **save** Chat before running Evaluate, because Evaluate runs the saved draft (§2).
A sticky note in 04 says so.

## 6. 03 Chunk inspector

Webhook → HTTP scroll of the account's collection (all points, payload only) → Code builds HTML →
Respond to Webhook (`text/html`). The page shows:

- a summary line: number of chunks, number of documents, timestamp;
- one section per document (by `metadata.source`) with its chunk count and the share of
  boilerplate characters;
- each chunk in a box with its text, with **boilerplate highlighted in red**. "Boilerplate" here
  uses the **fixed pattern list** of §7.2, the same list the context-noise metric uses;
- an empty state ("No chunks yet: run 01 Index documents") if the collection does not exist.

Plain HTML and inline CSS, no external assets.

## 7. 04 Evaluate

```
Start ─▶ Run label ─▶ Golden set ─▶ Loop over questions ─▶ Call Chat (02) ─▶ Score question ─┐
                                          ▲─────────────────────────────────────────────────┘
                                   (done) ─▶ Judge (LLM) ─▶ Summarise run ─▶ Save run (Data Table)
```

- **Run label:** a Set node with `label`, which the student edits (`naive`, `+boilerplate`, …).
- **Golden set:** a Set/Code node holding q01–q09 (`id`, `question`, `source_file`,
  `expected_keywords`, `answer_marker`), rendered at provisioning from `corpus/golden-set.yaml`
  through the placeholder `__GOLDEN_SET__`. The instructor fields (`problem`, `naive_behaviour`,
  `fixed_behaviour`) are left out.
- **Call Chat:** Execute Workflow node, workflow ID `__CHAT_WORKFLOW_ID__`, one call per question.

### 7.1 Metrics

| Metric | Over | Definition | Deterministic |
|---|---|---|---|
| **Top-1 hit rate** | q01–q08 | Share of questions where the best-ranked retrieved chunk has `source == source_file` and contains `answer_marker` (case-insensitive, whitespace ignored). Top-1 rather than top-k: with 5 documents the answer chunk is in the top 5 for every question even naively (measured), so hit@5 cannot show any fix. | yes |
| **Answer correctness** | q01–q09 | q01–q08: all `expected_keywords` occur in the answer (case-insensitive, whitespace ignored). q09: the judge says the answer states the information is not in the documents. | mostly |
| **Faithfulness** | q01–q09 | Share of answers the judge rates "every statement is supported by the retrieved chunks". An abstention counts as faithful. | no |
| **Context noise** | all retrieved chunks | Boilerplate characters ÷ all characters of all retrieved chunks, using the fixed pattern list. | yes |

The **judge** is one LLM call per question (HTTP like Chat's LLM node, `uni-gpt`, temperature 0), which returns JSON
`{"supported": bool, "abstained": bool}`. If the JSON cannot be parsed, the question counts as not
faithful and the reason is stored.

### 7.2 Boilerplate pattern list

One list, defined once in the template source (`workflows/code/boilerplate.js`) and inlined into 03
and 04 by the provisioner, so the inspector and the metric always agree. It matches the corpus
furniture from the corpus spec §3.1: the #1 header line, the #1 disclaimer (also when split across
lines), `Seite X von Y`, the #4 running head `IT-Leitfaden – Export aus WikiPro 4.2 – …`, and `- n -`
page numbers. The Remove-boilerplate fix node (§4) deliberately does **not** use this list; it uses
the generic repetition rule, so the metric measures the fix and does not reuse it.

### 7.3 Data Table "Evaluation runs"

| Column | Type | Content |
|---|---|---|
| `label` | string | the run label |
| `run_at` | date | when the run finished |
| `hit_rate` | number | 0–1 |
| `correctness` | number | 0–1 |
| `faithfulness` | number | 0–1 |
| `context_noise` | number | 0–1 |
| `details` | string | JSON array, per question: `id`, `hit`, `correct`, `faithful`, `answer` (first 500 chars), `top_source`, `top_score` |

The Save-run node references the table by ID (`__RUNS_TABLE_ID__`).

## 8. 05 Results

Webhook → Data Table "get all rows" → Code builds HTML → Respond to Webhook. It shows:

- **Run history**, newest first: label, time, the four metrics as percentages, each cell coloured
  relative to the first ("naive") run (better/worse);
- **Latest run per question:** id, question, ✓/✗ for hit, correct and faithful, the answer, and the
  top source with its score;
- a short legend that explains the four metrics in one sentence each;
- an empty state ("No runs yet: run 04 Evaluate").

## 9. Lecture flow and expected effects

1. Run 01 naive, chat a little, open the chunk inspector (headers, footers, `Pass-↵wörter`, a CSV
   blob for the Excel file).
2. Run 04 with label `naive`; open the results page.
3. Enable one fix at a time on the `simple` parser, re-index, re-evaluate:
   Remove boilerplate → Format fix → Rows as records → Score threshold + Strict prompt.
4. Instructor reveals the 2023 file; students exclude it in "Read files".
5. Enable Use Docling: "a better parser fixes several problems at once". Discuss the Docling
   artefacts (`&amp;`, ` · · ·`) still visible in the inspector.

Expected direction (the real numbers are measured during implementation and recorded in the
README's instructor section):

| Step | Effect |
|---|---|
| naive | context noise ≈ 9 %; top-1 hit 7/8 (q05's best chunk comes from the 2023 file); q09 is answered (hallucinated or hedged) |
| + Remove boilerplate | context noise drops sharply |
| + Format fix | #4 chunks become readable (inspector); no deterministic metric moves |
| + Rows as records | each lessons-learned row is one readable chunk (inspector); q08's answer chunk scores higher (0.588 → 0.657) |
| + threshold + strict | q09 abstains; faithfulness rises |
| − 2023 file | q03–q05 answer with the 2025 values |
| + Docling | low noise even without the boilerplate fix; tables come out as Markdown tables |

## 10. Provisioning

Changes to `provisioner/`:

- **Templates:** `workflows/01-index.json` … `05-results.json`, plus `workflows/code/boilerplate.js`.
  New placeholders: `__CHAT_MODEL__` (first chat model from settings, `uni-gpt`),
  `__CHAT_WORKFLOW_ID__`, `__RUNS_TABLE_ID__`, `__GOLDEN_SET__`, `__DOCLING_URL__`, and
  `__CODE_<NAME>__` for each `workflows/code/<name>.js` (shared code is pulled in with `// @include boilerplate.js`). Webhook nodes get `path: "__ACCOUNT__/chunks"` (resp. `/results`) and
  `webhookId: "__ACCOUNT__-chunks"` (resp. `-results`). `render()` keeps raising on leftovers.
- **Order per account:** ensure the Data Table "Evaluation runs" exists (create if missing) →
  import 02 Chat (if missing) → look up 02's ID by name → import 00, 01, 03, 04, 05 (each if missing)
  → publish 03 and 05 (if not active). Re-running never overwrites student work.
- **`reset [account]`:** delete all workflows (including archived), drop the Data Table and the
  Qdrant collection, then provision as above.
- **Check account `ragcheck`:** a separate constant `CHECK_ACCOUNT`, not part of `ACCOUNT_NAMES`.
  `setup` provisions it exactly like the others; handouts and access cards skip it. Only
  `check.sh --rag` uses it.
- **Handouts:** each card gets the two page URLs.

## 11. Testing and acceptance

| Level | What | Where |
|---|---|---|
| Unit (provisioner, pytest) | Every template renders without leftover placeholders and is valid JSON; all fix nodes (`Use Docling`, `Format fix`, `Remove boilerplate`, `Rows as records`, `Score threshold`, `Strict prompt`) are `disabled: true`; node names the check relies on exist; the golden set is embedded without instructor fields; webhook paths and IDs contain the account name; provisioning order and idempotency with a fake n8n client. | `run-tests.sh` |
| Unit (Code-node JS) | The JS of Format fix, Remove boilerplate, Rows as records, Sheet to text and the metric functions is extracted from the templates and run with Node in the n8n container: against the real simple and Docling extractions of `lab/docs/`, Format fix output equals `format_fix.py` output; after Remove boilerplate no pattern from §7.2 matches; Rows as records produces 14 records with `Thema` filled; the metric functions score hand-made fixtures correctly. | `run-tests.sh` |
| Unit (corpus) | `format_fix.py` gains the Markdown-structure rule, with tests; existing corpus checks stay green. | `run-tests.sh` |
| Integration `check.sh --rag` | On `ragcheck`: reset, then three states, each = patch the workflows over REST (node `disabled` flags, file pattern), run 01, run 04, read the saved run. **naive**; **simple + all fixes, 2023 excluded**; **Docling + Rows as records + threshold + strict, 2023 excluded**. Resets `ragcheck` at the end. | before the lecture, on the tower |

Assertions in `check.sh --rag`:

- **FAIL (deterministic):** each state indexes all expected files (2023 absent where excluded);
  context noise in both fixed states is < ½ of naive; q05's top-1 hit is ✗ naive and ✓ in both fixed
  states; top-1 hit rate in both fixed states is ≥ 7/8 and > naive; the 03 and 05 pages answer 200 with the expected
  headings.
- **WARN (LLM):** correctness ≥ 7/9 in the fixed states; q09 abstains in the fixed states;
  faithfulness ≥ naive.

Each LLM-dependent check runs once (not 3× as the parent spec said), to keep the uni-API load and the
runtime reasonable; WARNs never block the lecture. `check.sh --load` (parent spec) uses the same REST
helpers to run 01 + 04 for all accounts in parallel.

## 12. Sticky notes

English, one per fix node plus one per workflow. Every fix note answers: **what it does**, **why it
matters for RAG**, **what to look for** in the inspector and on the results page. Notes must not
mention the 2023 file. The "Read files" note only says what the pattern does.

## 13. Changes to other documents and code

- Parent spec: §4 and §5 are replaced by a summary and a pointer to this spec (as was done for §3);
  §2.5's `reset.sh` row mentions the Data Table; `ragcheck` is noted in §2.4.
- `corpus/build/format_fix.py`: the Markdown-structure rule (§4), so the corpus checks and the n8n
  node stay identical.
- README: an instructor section covering the lecture flow (§9), the measured numbers, what to
  reveal when, and what to do if numbers look odd (re-index forgotten, Chat not saved, model mismatch).

## 14. Out of scope

- Query rewriting, reranking, hybrid search, metadata filters by version or date.
- A structured-data route for the Excel file (the old "extension ⑤").
- Per-question drill-down history across runs (only the latest run gets a per-question view).
- Authentication on the webhook pages.
