# Dramatic naive baseline — every document gets a stale twin

Status: approved (brainstorm 2026-11-28)
Related: `2026-11-28-harder-corpus-design.md` (extends it), `2026-11-24-document-corpus-design.md`,
`2026-11-24-rag-workflows-design.md`

## Goal

Make the naive RAG baseline fail *dramatically* so the lecture lands its core point: **without a data
pipeline the RAG system is broken; with proper data it reaches full potential.** Target the deterministic,
model-independent metric — **naive top-1 hit rate ~1–3/8, optimized 8/8** — so the before/after is large
and reproducible offline. Correctness/faithfulness remain the model-dependent payoff, confirmed on the tower.

The harder-corpus spec got naive to ~6/8: too gentle, because three of eight questions have **no competing
document** (q06/q07, IT guide) and the handbook twin did not reliably win. This spec removes that ceiling by
giving **every policy/guide a stale twin that out-ranks the current doc on naive**, all removed by the single
dedup fix.

## Mechanism (honest, not rigged)

Retrieval ranking is deterministic given corpus text + chunking. A stale twin out-ranks the current doc when
its answer passage is **cleaner and more similar to the question** — both true of a real outdated duplicate:

- The **current** docs are degraded by parsing (table-flattening, `~`-split words, boilerplate) → their answer
  chunk embeds poorly.
- The **stale** twin is clean and its (wrong) answer passage echoes the question's wording — how an old policy
  version actually reads.

Both levers are deterministic and asserted offline; nothing depends on the LLM. The fixes the lab already ships
recover everything: the **dedup exclude** drops every stale twin, and *Format fix* / *Use Docling* /
*Remove boilerplate* / *Rows as records* clean the current docs.

## Robust vs. measurement-driven levers

- **Robust (guaranteed misses):**
  - **IT guide (q06, q07):** current `_2025` keeps its `~` word-splits (the format problem) → broken chunk;
    the new `_2021` twin is clean with wrong values → clean chunk wins.
  - **Handbook (q01, q02):** the `_2022` twin's wrong passages are rewritten to echo the questions and stay
    clean; the `_2025` answer chunk is diluted by page boilerplate → twin wins.
  - **Travel q05** already misses (2023 wins) — unchanged.
  These five misses alone put naive ≤ 3/8.
- **Measurement-driven (apply only if naive still > target):**
  - **Travel q03/q04:** both versions are identical flattened tables, so a reliable flip needs a
    question-echoing clean prose line added to the **2023 twin only** (e.g. "Das Tagesgeld für Deutschland
    beträgt 35,00 €."). Add it per-question only if `check --rag` shows q03/q04 still hit on naive.
- **Honest survivor:** q08 (Excel) has no cross-doc twin; it stays as the "right file retrieved, structure
  unusable" case and may remain a naive hit.

## Non-goals

- No new golden questions, no new RAG-fix nodes, no new workflows (the dedup fix already exists).
- Not tuning stale passages to the stand-in model's answer *text*; we tune *retrieval ranking*, which is
  deterministic. Correctness numbers stay provisional until the tower.
- No heavy extra format/boilerplate damage to current docs beyond what already exists (keeps everything
  recoverable by one fix; avoids a rigged-looking strawman).

## Changes

### 1. IT guide becomes versioned, with a clean stale 2021 twin

- `corpus/src/04-it-leitfaden.md` → `04-it-leitfaden.md.j2` + `04-it-leitfaden.versions.yaml`, mirroring the
  handbook/travel pattern.
- The word-splits become a template variable `brk` so only the current doc carries them:
  `Pass{{ brk }}wörter`, `Ticket{{ brk }}portal`, `Bereitschafts{{ brk }}hotline`. `brk = "~"` for 2025,
  `brk = ""` for 2021 (clean).
- Parametrised facts:

  | Fact | 2025 (current, correct) | 2021 (stale, wrong) | Question |
  |---|---|---|---|
  | Password min length | **14 Zeichen** | **8 Zeichen** | q06 |
  | After-hours support | **Bereitschaftshotline +43 512 0000 99** | **no hotline — e-mail an it-notdienst@mcit.example** | q07 |
  | `brk` (word-split char) | `~` | `` (clean) | — |
  | Stand / running head | current (2025 export) | old (2021 export) | — |

- `build.py`: render loop over `("2025", "2021")` producing **`IT-Leitfaden_2025.pdf`** (current, keeps the
  `~` splits and the legacy renderer) and **`IT-Leitfaden_2021.pdf`** (stale, clean). Both via
  `render_legacy_pdf`; `running_head` comes from the version.
- On naive, q06/q07's current chunk is `~`-broken, so the clean 2021 twin's chunk out-ranks it → both miss.
  After the dedup fix the 2021 twin is gone and *Format fix*/Docling clean the 2025 chunk → both hit.

### 2. Strengthen the handbook 2022 twin (q01, q02)

- In `01-mitarbeiterhandbuch.md.j2`, the home-office and Krankmeldung answer sentences are phrased to echo the
  questions, using the version's facts. The 2022 values already differ (2 Tage / 8:00 / Personalabteilung); the
  change is **wording + a clean standalone answer sentence** so the 2022 chunk out-ranks the boilerplate-diluted
  2025 chunk. The 2025 keeps correct facts (3 / 9:00 / Teamleitung) and the `weiterbildung_budget: null` q09 trap.
- Example phrasing (applies to both versions via the template, values from `v`):
  "Home-Office: Pro Woche sind **maximal {{ v.home_office_days }} Home-Office-Tage** erlaubt."
  "Krankmeldung: Melden Sie sich bis **{{ v.krank_time }} Uhr** bei der **{{ v.krank_recipient }}**."

### 3. Travel 2023 twin (q03, q04) — measurement-driven

- Leave `02-reisekosten.*` as-is initially. If `check --rag` shows q03 or q04 still hits on naive, add a
  conditional clean prose line to the **stale version only**, guarded in the template
  (`{% if v.is_stale %} … {% endif %}`), echoing the question with the 2023 value. `is_stale: true` added to the
  2023 block, `false`/absent for 2025. Add per question only as needed to reach the target; record what was added.

### 4. Dedup fix refines to one clean rule

- Rename the current IT guide to carry `_2025`, so **every current doc is `*_2025*` or the Project DB** and no
  current doc is matched by a bare prefix.
- `provisioner/lab/rag.py` `DOCS_WITHOUT_STALE`: `/lab/docs/{IT-*,Projekt-*,*_2025*}` →
  **`/lab/docs/{Projekt-*,*_2025*}`** — "index the project database and every 2025 document." Drops all three
  stale twins (`*_2023*`, `Mitarbeiterhandbuch_2022`, `IT-Leitfaden_2021`). Still negation-free (n8n 2.48
  fast-glob has no extglob; `!(…)` never matches), so the brace list stays the mechanism.
- Update the comment above `DOCS_WITHOUT_STALE` to the new rule and the three excluded files.
- `DOCS_ALL = "/lab/docs/*"` (naive) is unchanged — naive still indexes everything.

### 5. Checks (`provisioner/lab/checks.py`)

- `STALE_DOCS` += `IT-Leitfaden_2021.pdf` → `{Reisekosten-Richtlinie_2023.pdf, Mitarbeiterhandbuch_2022.pdf,
  IT-Leitfaden_2021.pdf}`.
- `RAG_DOCS`: rename `IT-Leitfaden.pdf` → `IT-Leitfaden_2025.pdf`, add `IT-Leitfaden_2021.pdf` (so expected =
  all six… now seven files; fixed expects `RAG_DOCS - STALE_DOCS` = four current docs).
- **New deterministic gate in `run_rag_check`:** assert **naive top-1 ≤ 3/8** (over the 8 answerable questions).
  Safe as a hard absolute because top-1 is model-independent; this locks the drama into the suite. Keep the
  existing comparative gates (optimized = 8/8 and > naive; noise < ½ naive; q05 naive-miss→fixed-hit;
  q09 abstains only when fixed). The glob↔`STALE_DOCS` consistency test extends to the three stale files.

### 6. Golden set (`corpus/golden-set.yaml`)

- q06/q07 `source_file` → `IT-Leitfaden_2025.pdf`.
- `naive_behaviour` notes updated for q01, q02 (clean 2022 twin wins), q06 ("stale 2021 says 8 Zeichen; clean
  twin out-ranks the `~`-broken 2025 chunk"), q07 ("stale 2021 names an e-mail notdienst, no Bereitschaftshotline;
  clean twin wins"). Questions, `expected_keywords`, and `answer_marker` are unchanged (correct answers stay 14 /
  Bereitschaftshotline / 3 / 9:00+Teamleitung).

### 7. Verify (`corpus/build/verify.py`)

- Extend handbook/IT checks: assert the **2021 IT extraction** has "8 Zeichen" and the e-mail notdienst and **no**
  "Bereitschaftshotline"; assert the **2025 IT** simple extraction shows the `~`/line-split tokens and the Docling
  extraction restores "14 Zeichen" and "Bereitschaftshotline"; assert the strengthened handbook 2022 passages
  ("maximal 2 Home-Office-Tage", "8:00", "Personalabteilung") exist. New fixtures as needed.

### 8. Build, fixtures, workflow tests

- `build.py`/`build.sh` FILES: replace `IT-Leitfaden.pdf` with `IT-Leitfaden_2025.pdf` and add
  `IT-Leitfaden_2021.pdf`. The `build.sh` prune step removes the old `IT-Leitfaden.pdf` from `lab/docs/`.
- Regenerate `workflows/tests/fixtures/` for the two IT files (remove the old `IT-Leitfaden.pdf.*` three).
- `workflows/tests/index-text.test.mjs` `PDFS`: `IT-Leitfaden.pdf` → `IT-Leitfaden_2025.pdf`; keyword maps keyed
  on the new name. (The 2021 twin needs no test reference.)
- `lab/docs/`: `git rm IT-Leitfaden.pdf`; the build publishes `IT-Leitfaden_2025.pdf` + `IT-Leitfaden_2021.pdf`.

### 9. README

- Update the "Running the lecture" table with the new measured offline numbers (naive ~1–3/8 → fixed 8/8; noise)
  and the refined exclude rule "index only the Project DB and 2025 documents", listing all three stale twins.
  Keep the "mock LLM — correctness/faithfulness measured on the tower" caveat.

## Expected results (confirm by measurement)

- Naive top-1 **~1–3/8** (robust misses q01,q02,q05,q06,q07; q03/q04/q08 variable), optimized **8/8**.
- Context noise unchanged-or-lower → ~0 when fixed.
- Correctness/faithfulness swing confirmed on the tower.

## Verification

1. `corpus/build/verify.py` green on the new extractions (IT 2021 facts, IT 2025 split/restored, handbook 2022
   passages).
2. `./run-tests.sh` green: corpus, golden-set, workflow-template (new PDF name/keywords), provisioner
   (RAG_DOCS/STALE_DOCS, glob consistency, naive-≤3/8 gate wiring).
3. PoC stack (`LAB_MODE=poc`): `corpus/build.sh` rebuilds + re-verifies; `./check.sh --rag` measures the delta.
   Iterate the travel measurement-driven lever (§3) until naive ≤ ~3/8 and fixed = 8/8. Record offline numbers.
4. Tower (later, real model): re-run `./check.sh --rag`; confirm the correctness/faithfulness swing and the q09
   trap; record real numbers in the README.

## Risks

- **Same-structure travel twins rank near-tie.** Mitigated: travel is measurement-driven (§3), not a guaranteed
  miss; the robust IT + handbook levers already reach the target.
- **Looks rigged if naive is too low (e.g. 0/8).** Mitigated: keep q08 (and likely q03/q04) as honest naive
  hits; target ~2/8, not 0/8; every stale twin is a plausible real old version.
- **Model-dependence of correctness.** Mitigated: headline rests on deterministic retrieval + noise; checks gate
  the deterministic delta (incl. the hard naive ≤ 3/8 gate); correctness confirmed on the tower.
- **Rename fallout.** The IT rename touches golden set, glob + comment, build FILES, fixtures, workflow PDFs, and
  `lab/docs/`; the glob↔`STALE_DOCS` test and the build prune step guard it.
- **Slow iteration** (`check --rag` 80–270 s). Accept; verify extractions first, minimise `--rag` passes.
