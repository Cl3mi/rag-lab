# Harder baseline corpus — dramatic naive→optimized improvement

Status: approved (brainstorm 2026-11-28)
Related: `2026-11-24-document-corpus-design.md`, `2026-11-24-rag-workflows-design.md`

## Goal

Make the RAG lab's naive baseline visibly bad and the optimized pipeline near-perfect, so the
lecture shows a large, defensible before/after. The swing in **top-1 hit rate** and **context noise**
must be real and reproducible offline (model-independent). The swing in **correctness/faithfulness**
is the pedagogical payoff but is model-dependent; it is designed for, sketched with the offline
stand-in model, and confirmed on the tower against the real model before the lecture.

Approach C (chosen): keep the existing 9 golden questions; amplify failure modes the lab already
teaches; make **two stale "shadow" documents** the central villains, removed by one dedup fix.

## Non-goals

- No new golden questions, no new RAG-fix nodes, no new workflows.
- Not tuning for the stand-in model's answer text. Correctness numbers are provisional until the tower.
- No keyword-tightening of the golden set here (tracked separately; depends on real-model answers).

## Descoped during implementation (2026-11-28)

- **§2 (harder parsing/noise) was not implemented.** The handbook already carries per-page header/footer/page-number
  boilerplate (verified by `check_handbook`), and the IT guide's `~` word-splits already exist and are verified, so
  adding more was low value and risky. The whole naive→optimized delta now rests on the two stale shadows. Measured
  naive top-1 is 5–6/8 and context noise ~7 % (not the lower numbers §5 anticipated).
- **§5 numeric gates stay comparative, not absolute.** `run_rag_check` keeps its existing comparative assertions
  (optimized ≥ 7/8 and > naive; noise < ½·naive; q05 naive-miss → fixed-hit). No hard "naive ≤ 5/8 / noise ≥ 0.15"
  gate was added: with the PoC stand-in it would be flaky, and on the real model it could fail even when the pipeline is
  correct. The glob↔`STALE_DOCS` consistency test (`test_docs_without_stale_glob_matches_stale_docs`) replaces the
  §3 "note-and-value agree" test, since the exclude is a manual `fileSelector` edit documented in the README, not a
  deactivated workflow node.

## Mechanism

Naive retrieval fails because stale, near-duplicate documents outrank or corrupt the answer chunk, and
heavy boilerplate + broken words dilute it. The fixes the lab already ships recover it:
*Remove boilerplate*, *Format fix*, *Use Docling*, *Rows as records*, *Score threshold*/*Strict prompt*,
and the **exclude pattern** in 01 Index that drops stale files. The travel policy is already shadowed
(`Reisekosten-Richtlinie_2023.pdf` vs `_2025.pdf`); this spec adds the same for the handbook and hardens
parsing/noise.

## Changes

### 1. Handbook becomes versioned, with a stale 2022 shadow

- Templatize `corpus/src/01-mitarbeiterhandbuch.md` → `01-mitarbeiterhandbuch.md.j2` +
  `01-mitarbeiterhandbuch.versions.yaml`, mirroring the travel-policy pattern (`02-reisekosten.*`).
- Produce two PDFs: `Mitarbeiterhandbuch_2025.pdf` (current; rename of today's file) and
  `Mitarbeiterhandbuch_2022.pdf` (stale shadow). `build.py` and `build.sh`'s FILES list updated.
- Values:

  | Fact | 2025 (current, correct) | 2022 (stale, wrong) | Question |
  |---|---|---|---|
  | Home-office days/week | **3** | **2** | q01 |
  | Krankmeldung time + recipient | **9:00 Uhr, Teamleitung** | **8:00 Uhr, Personalabteilung** | q02 |
  | Weiterbildungsbudget | *none (not mentioned)* | **1.500 € pro Jahr** | q09 |

- q09 trap: current policy has no budget (correct answer: abstain). The stale doc invents
  "1.500 € pro Jahr", so naive answers it with a source; after dedup the model abstains again.

### 2. Harder parsing and noise (naive worse; offline-measurable)

- **Boilerplate** (`render_legacy.py` / layout): a running header (doc title + version), a confidentiality
  footer, and "Seite X von Y" on **every** page, so every page-edge chunk carries ~3–4 furniture lines.
  Applies to both handbook versions and the IT guide. *Remove boilerplate* and Docling drive noise to ~0.
- **Format** (forced `~` splits in the `.j2`/md sources): break answer-bearing words across line ends in the
  naive-parsed PDFs — q06 ("Zei~chen" around "14 Zeichen"), q07 (keep "Bereitschafts~hotline"), and the
  handbook answer sentences for q01/q02. *Format fix* and Docling restore them. Numbers themselves are never
  split (can't be), only surrounding answer words, so the chunk text is garbled but the fix is clean.

### 3. Dedup fix excludes both shadows

- Rename makes the current files share the `_2025` marker. The naive include-glob in `workflows/01-index.json`
  *Read files* changes from `/lab/docs/{IT-*,Mitarbeiter*,Projekt-*,*_2025*}` to
  **`/lab/docs/{IT-*,Projekt-*,*_2025*}`** — "the undated IT guide and Excel, plus everything from 2025" —
  excluding both `*_2023*` and `Mitarbeiterhandbuch_2022.pdf`.
- Update the deactivated fix node's value, its sticky-note text, and the workflow-code test that asserts the
  note and the value agree.

### 4. Golden set (`corpus/golden-set.yaml`)

- `source_file` for q01/q02/q09 → `Mitarbeiterhandbuch_2025.pdf` (renamed).
- q01/q02 `naive_behaviour`: note the stale 2022 competitor (2 Tage / 8:00 / Personalabteilung).
- q09: `source_file` stays `null`, `expected_keywords` stays `[]`; `naive_behaviour` = "answers ~1.500 €
  from the stale 2022 handbook"; `fixed_behaviour` = "stale doc excluded; says no budget in current policy".
- Keywords otherwise unchanged.

### 5. Check thresholds (`provisioner/lab/checks.py` `run_rag_check`)

- Retune the numeric gates so they assert the **delta**, robust to the model:
  - naive top-1 hit clearly degraded (gate: naive ≤ ~5/8, over the 8 answerable questions — q09 has no
    hit) and optimized = 8/8 and strictly > naive;
  - naive context noise high (gate: ≥ ~0.15) and optimized ~0 (≤ half naive, as today);
  - q09 abstains only in the fixed state (unchanged assertion, now a stronger signal).
- Keep assertions comparative (optimized vs naive) rather than hard absolutes where possible, so a
  stronger real model does not fail the check.

### 6. README

- Update "Running the lecture" measured table with the new offline (stand-in) numbers, clearly labelled
  "mock LLM — correctness/faithfulness measured on the tower", plus the two-stale-doc exclude rule.

## Verification

1. `corpus/build/verify.py`: assert the planned problems exist in the extractions — 2022 handbook has
   "2 Tage"/"8:00"/"1.500", the split tokens appear in the simple extraction, boilerplate furniture on each
   page, and Docling extraction restores them. New fixtures as needed.
2. `./run-tests.sh` green: corpus, golden-set, workflow-template (exclude pattern/note), provisioner.
3. PoC stack (`LAB_MODE=poc`): `corpus/build.sh` rebuilds and re-verifies against the live stack, then
   `./check.sh --rag` measures the new naive↔optimized delta. Record offline numbers.
4. Tower (later, real model): re-run `./check.sh --rag`; confirm correctness/faithfulness swing and q09
   trap; record real numbers in the README.

## Risks

- **Model-dependence of correctness.** Mitigated: headline reliability rests on retrieval+noise; checks
  gate on deltas; correctness confirmed on the tower.
- **Over-hardening (unrecoverable).** Mitigated: every added problem maps to an existing fix; verifier asserts
  the fixed extraction is clean.
- **Slow iteration** (`check --rag` 80–270 s). Accept; minimise passes by verifying extractions first.
- **Pattern/rename fallout.** The rename touches the golden set, the exclude glob + note, and the build FILES
  list; the workflow-template test guards the glob/note agreement.
