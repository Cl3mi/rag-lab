# Harder Baseline Corpus Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a stale 2022 handbook shadow (mirroring the existing 2023 travel shadow) so naive RAG is poisoned on 6 of 9 golden questions and the dedup fix recovers them, producing a dramatic naive→optimized swing.

**Architecture:** Templatize the handbook into a current (2025) + stale (2022) pair driven by one Jinja template and a versions YAML, exactly like `02-reisekosten.*`. Rename the current handbook to carry the `_2025` marker so one include-glob keeps the current year and drops both stale files. Retune the RAG check to assert the delta.

**Tech Stack:** Python (Jinja2, WeasyPrint, reportlab, openpyxl, pytest), n8n workflow JSON, bash.

**Scope note (trim from spec §2):** The spec listed extra boilerplate + word-split hardening. The handbook already carries per-page header/footer/page-number boilerplate (verified by `check_handbook`), and the IT guide's word-splits already work and are verified. Adding more is low value and risky, so this plan omits it and concentrates the delta in the stale-shadow correctness trap. Retrieval/noise move modestly; correctness moves a lot (confirmed on the tower).

**Villain map after this plan (stale → poisons):** `Reisekosten-Richtlinie_2023.pdf` → q03,q04,q05 (already present); `Mitarbeiterhandbuch_2022.pdf` → q01,q02,q09 (new). The include-glob `/lab/docs/{IT-*,Projekt-*,*_2025*}` drops both.

---

### Task 1: Handbook versions data + template (render 2025 and 2022)

**Files:**
- Create: `corpus/src/01-mitarbeiterhandbuch.versions.yaml`
- Create: `corpus/src/01-mitarbeiterhandbuch.md.j2`
- Delete: `corpus/src/01-mitarbeiterhandbuch.md`
- Modify: `corpus/build/build.py` (FILES tuple + handbook render loop)
- Modify: `corpus/build.sh` (FILES array)
- Test: `corpus/build/tests/test_build.py`

- [ ] **Step 1: Write the versions YAML**

Create `corpus/src/01-mitarbeiterhandbuch.versions.yaml`:

```yaml
# Current (2025) and outdated (2022) staff handbook. Same template, different facts.
"2025":
  file: Mitarbeiterhandbuch_2025.pdf
  version: "4.0"
  stand: Jänner 2025
  created: "2025-01-13T09:00:00+01:00"
  home_office_days: 3
  krank_time: "9:00"
  krank_recipient: Teamleitung
  # Weiterbildung: current policy gives NO budget figure (q09 must stay unanswerable here).
  weiterbildung_budget: null
"2022":
  file: Mitarbeiterhandbuch_2022.pdf
  version: "3.1"
  stand: Februar 2022
  created: "2022-02-11T09:00:00+01:00"
  home_office_days: 2
  krank_time: "8:00"
  krank_recipient: Personalabteilung
  # Stale doc invents a budget that the current policy does not contain (the q09 trap).
  weiterbildung_budget: "1.500 € pro Person"
```

- [ ] **Step 2: Write the Jinja template**

Create `corpus/src/01-mitarbeiterhandbuch.md.j2` by copying the entire current `corpus/src/01-mitarbeiterhandbuch.md` verbatim, then changing exactly four spots:

1. The header line:
```jinja
**Version {{ v.version }} · Stand: {{ v.stand }} · Verantwortlich: Human Resources**
```
2. In `## Home-Office`, the first sentence:
```jinja
Mitarbeitende können bis zu {{ v.home_office_days }} Tage pro Woche im Home-Office arbeiten, in Abstimmung mit der Teamleitung.
```
3. In `## Krankmeldung`, the first sentence:
```jinja
Im Krankheitsfall melden Sie sich bitte bis {{ v.krank_time }} Uhr bei Ihrer {{ v.krank_recipient }} und per E-Mail an hr@mcit-consulting.example.
```
4. In `## Weiterbildung`, append one sentence driven by the budget (so 2025 says nothing new, 2022 states the trap). After the existing paragraph add:
```jinja
{% if v.weiterbildung_budget %}Das jährliche Weiterbildungsbudget beträgt {{ v.weiterbildung_budget }} und wird im Entwicklungsgespräch verplant.{% endif %}
```

- [ ] **Step 3: Delete the old flat handbook source**

Run: `git rm corpus/src/01-mitarbeiterhandbuch.md`

- [ ] **Step 4: Update build.py to render both versions**

In `corpus/build/build.py`, replace the single handbook render block:

```python
    md = env.get_template("01-mitarbeiterhandbuch.md").render(ueber_uns=ueber_uns)
    built.append(render_pdf(md, out / "Mitarbeiterhandbuch.pdf", title="Mitarbeiterhandbuch",
                            header=HANDBOOK_HEADER, created="2025-01-13T09:00:00+01:00"))
```

with a versioned loop (mirrors the travel loop directly below it):

```python
    hb_versions = yaml.safe_load((src / "01-mitarbeiterhandbuch.versions.yaml").read_text(encoding="utf-8"))
    for year in ("2025", "2022"):
        v = hb_versions[year]
        md = env.get_template("01-mitarbeiterhandbuch.md.j2").render(ueber_uns=ueber_uns, v=v)
        built.append(render_pdf(md, out / v["file"], title=f"Mitarbeiterhandbuch {year}",
                                header=HANDBOOK_HEADER, created=v["created"]))
```

And update the `FILES` tuple at the top of `build.py`:

```python
FILES = (
    "Mitarbeiterhandbuch_2025.pdf",
    "Mitarbeiterhandbuch_2022.pdf",
    "Reisekosten-Richtlinie_2025.pdf",
    "Reisekosten-Richtlinie_2023.pdf",
    "IT-Leitfaden.pdf",
    "Projekt-Wissensdatenbank.xlsx",
)
```

- [ ] **Step 5: Update the FILES array in build.sh**

In `corpus/build.sh`, replace the `FILES=(...)` array:

```bash
FILES=(Mitarbeiterhandbuch_2025.pdf Mitarbeiterhandbuch_2022.pdf
       Reisekosten-Richtlinie_2025.pdf Reisekosten-Richtlinie_2023.pdf
       IT-Leitfaden.pdf Projekt-Wissensdatenbank.xlsx)
```

- [ ] **Step 6: Update test_build.py to expect both handbooks**

In `corpus/build/tests/test_build.py`, find the expected-filenames assertion (it references `Mitarbeiterhandbuch.pdf`) and replace that entry with the two version filenames `Mitarbeiterhandbuch_2025.pdf` and `Mitarbeiterhandbuch_2022.pdf`. Read the file first to match its exact assertion style.

- [ ] **Step 7: Run the build test in the corpus image**

Run: `cd corpus/build && docker build -q -t rag-lab-corpus . && docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/../../corpus:/corpus" rag-lab-corpus pytest -q tests/test_build.py`
Expected: PASS (both handbook PDFs built).

- [ ] **Step 8: Commit**

```bash
git add corpus/src/01-mitarbeiterhandbuch.versions.yaml corpus/src/01-mitarbeiterhandbuch.md.j2 corpus/build/build.py corpus/build.sh corpus/build/tests/test_build.py
git rm corpus/src/01-mitarbeiterhandbuch.md
git commit -m "feat(corpus): versioned handbook with a stale 2022 shadow"
```

---

### Task 2: Verifier asserts the handbook versions and the q09 trap

**Files:**
- Modify: `corpus/build/verify.py` (`check_handbook` and its caller)
- Test: `corpus/build/tests/test_verify.py`

- [ ] **Step 1: Write the failing verifier test**

In `corpus/build/tests/test_verify.py`, add a test that `check_handbook` flags the right facts. Read the file first for its fixture style (it passes page-text lists). Add:

```python
def test_handbook_versions_values():
    cur = ["... bis zu 3 Tage pro Woche ... bis 9:00 Uhr bei Ihrer Teamleitung ..."]
    old = ["... bis zu 2 Tage pro Woche ... bis 8:00 Uhr bei Ihrer Personalabteilung ... Weiterbildungsbudget beträgt 1.500 € pro Person ..."]
    results = check_handbook_versions(cur, old)
    assert all(r.ok for r in results), [r for r in results if not r.ok]
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd corpus/build && docker run --rm -v "$PWD/../../corpus:/corpus" rag-lab-corpus pytest -q tests/test_verify.py::test_handbook_versions_values`
Expected: FAIL (`check_handbook_versions` not defined).

- [ ] **Step 3: Implement the version checks in verify.py**

In `corpus/build/verify.py`, add after `check_handbook`:

```python
def check_handbook_versions(current_pages: list[str], stale_pages: list[str]) -> list[Result]:
    cur, old = squash("".join(current_pages)), squash("".join(stale_pages))
    return [
        Result("#5 current: 3 home-office days", squash("bis zu 3 Tage pro Woche") in cur),
        Result("#5 current: Krankmeldung 9:00 Teamleitung", squash("bis 9:00 Uhr") in cur and squash("Teamleitung") in cur),
        Result("#5 current: no Weiterbildungsbudget", squash("Weiterbildungsbudget") not in cur),
        Result("#5 stale: 2 home-office days", squash("bis zu 2 Tage pro Woche") in old),
        Result("#5 stale: Krankmeldung 8:00 Personalabteilung", squash("bis 8:00 Uhr") in old and squash("Personalabteilung") in old),
        Result("#5 stale: invents 1.500 € budget", squash("1.500") in old and squash("Weiterbildungsbudget") in old),
    ]
```

- [ ] **Step 4: Wire it into the verifier's main flow**

In `verify.py`'s `main`/driver (where `check_handbook` is called with the extracted pages), load both handbook extractions and call `check_handbook_versions(current_pages, stale_pages)`, appending its results. Read the surrounding code first; follow how travel's two versions are already loaded (`check_travel_old` consumes the 2023 extraction) and mirror it for `_2025` / `_2022`.

- [ ] **Step 5: Run the verifier test**

Run: `cd corpus/build && docker run --rm -v "$PWD/../../corpus:/corpus" rag-lab-corpus pytest -q tests/test_verify.py`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add corpus/build/verify.py corpus/build/tests/test_verify.py
git commit -m "test(corpus): verify handbook version facts and the q09 budget trap"
```

---

### Task 3: Rename handbook and register both stale docs in the checks

**Files:**
- Modify: `provisioner/lab/checks.py` (`RAG_DOCS`, add `DOC_2022`, exclude set)
- Test: `provisioner/tests/test_checks.py`

- [ ] **Step 1: Update the expected-files test (failing)**

In `provisioner/tests/test_checks.py`, update the `RAG_DOCS`/expected-files expectations: the handbook entry becomes `Mitarbeiterhandbuch_2025.pdf`, add `Mitarbeiterhandbuch_2022.pdf`, and the "fixed state excludes stale" expectation must drop **both** `Reisekosten-Richtlinie_2023.pdf` and `Mitarbeiterhandbuch_2022.pdf`. Read the file to match its assertion style.

- [ ] **Step 2: Run it to verify it fails**

Run: `docker build -q -t rag-lab-provisioner-test provisioner && docker run --rm -v "$PWD/workflows:/workflows:ro" -v "$PWD/corpus/golden-set.yaml:/golden-set.yaml:ro" rag-lab-provisioner-test pytest -q tests/test_checks.py`
Expected: FAIL (expected-files mismatch).

- [ ] **Step 3: Update checks.py**

In `provisioner/lab/checks.py` replace the doc constants (lines ~148-150):

```python
RAG_DOCS = frozenset({"IT-Leitfaden.pdf", "Mitarbeiterhandbuch_2025.pdf", "Mitarbeiterhandbuch_2022.pdf",
                      "Projekt-Wissensdatenbank.xlsx",
                      "Reisekosten-Richtlinie_2023.pdf", "Reisekosten-Richtlinie_2025.pdf"})
STALE_DOCS = frozenset({"Reisekosten-Richtlinie_2023.pdf", "Mitarbeiterhandbuch_2022.pdf"})
```

Replace the `exclude_2023` usages with a `exclude_stale` flag. In `RAG_STATES`, rename each `"exclude_2023": True` to `"exclude_stale": True`. In `run_rag_check`, change the expected line:

```python
            expected = RAG_DOCS - STALE_DOCS if config.get("exclude_stale") else RAG_DOCS
```

and in `_rag_state`:

```python
    files = {"Read files": {"fileSelector": rag.DOCS_WITHOUT_STALE}} if config.get("exclude_stale") else None
```

(`DOCS_WITHOUT_STALE` is defined in Task 4.)

- [ ] **Step 4: Run the provisioner tests**

Run: `docker run --rm -v "$PWD/workflows:/workflows:ro" -v "$PWD/corpus/golden-set.yaml:/golden-set.yaml:ro" rag-lab-provisioner-test pytest -q tests/test_checks.py`
Expected: PASS (after Task 4 lands `DOCS_WITHOUT_STALE`; if run before Task 4, import error — do Tasks 3 and 4 together before running).

- [ ] **Step 5: Commit**

```bash
git add provisioner/lab/checks.py provisioner/tests/test_checks.py
git commit -m "feat(check): register the stale handbook and exclude both stale docs"
```

---

### Task 4: Generalize the exclude glob to both stale documents

**Files:**
- Modify: `provisioner/lab/rag.py` (`DOCS_WITHOUT_2023` → `DOCS_WITHOUT_STALE`)
- Test: `provisioner/tests/test_checks.py:254`, `provisioner/tests/test_workflow_templates.py`

- [ ] **Step 1: Update the glob constant**

In `provisioner/lab/rag.py` line 16, replace:

```python
DOCS_WITHOUT_2023 = "/lab/docs/{IT-*,Mitarbeiter*,Projekt-*,*_2025*}"
```

with:

```python
DOCS_WITHOUT_STALE = "/lab/docs/{IT-*,Projekt-*,*_2025*}"
```

- [ ] **Step 2: Update references in tests and fixtures**

In `provisioner/tests/test_checks.py:254` change `rag.DOCS_WITHOUT_2023` → `rag.DOCS_WITHOUT_STALE`. Grep for any remaining `DOCS_WITHOUT_2023` and `_2023`-specific assertions in `provisioner/tests/test_workflow_templates.py` and update them to the new glob / both-stale expectation. Then update any `Mitarbeiterhandbuch.pdf` fixture references in `workflows/tests/*.mjs` and `corpus/build/tests/*.py` to `Mitarbeiterhandbuch_2025.pdf` (grep first; these are sample-input strings, not logic). Run: `grep -rn 'DOCS_WITHOUT_2023' provisioner` and `grep -rln 'Mitarbeiterhandbuch\.pdf' provisioner corpus workflows` must both return nothing.

- [ ] **Step 3: Run the provisioner suite**

Run: `docker run --rm -v "$PWD/workflows:/workflows:ro" -v "$PWD/corpus/golden-set.yaml:/golden-set.yaml:ro" rag-lab-provisioner-test pytest -q`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add provisioner/lab/rag.py provisioner/tests/test_checks.py provisioner/tests/test_workflow_templates.py
git commit -m "refactor(check): DOCS_WITHOUT_STALE excludes both stale versions"
```

---

### Task 5: Golden set — rename sources and make q09 the trap

**Files:**
- Modify: `corpus/golden-set.yaml`
- Test: `corpus/build/tests/test_golden_set.py` (if it asserts source files exist)

- [ ] **Step 1: Update q01, q02, q09**

In `corpus/golden-set.yaml`:
- q01 `source_file:` → `Mitarbeiterhandbuch_2025.pdf`; append to `naive_behaviour`: "The stale Mitarbeiterhandbuch_2022.pdf says 2 Tage, so naive may answer 2."
- q02 `source_file:` → `Mitarbeiterhandbuch_2025.pdf`; append to `naive_behaviour`: "The 2022 shadow says 8:00 Uhr and Personalabteilung, which naive may return instead."
- q09 keep `source_file: null`, `expected_keywords: []`, `answer_marker: null`; set `naive_behaviour:` "The stale Mitarbeiterhandbuch_2022.pdf invents a 1.500 € Weiterbildungsbudget; naive quotes it as if current." and `fixed_behaviour:` "Stale handbook excluded; the current policy has no budget figure, so the model abstains."

- [ ] **Step 2: Run the golden-set test**

Run: `cd corpus/build && docker run --rm -v "$PWD/../../corpus:/corpus" rag-lab-corpus pytest -q tests/test_golden_set.py`
Expected: PASS. If it asserts `source_file` values exist among built files, it now expects `Mitarbeiterhandbuch_2025.pdf` — fix the test's expected set if needed.

- [ ] **Step 3: Commit**

```bash
git add corpus/golden-set.yaml corpus/build/tests/test_golden_set.py
git commit -m "feat(corpus): golden set — q09 stale-budget trap and renamed handbook source"
```

---

### Task 6: README — new exclude rule and lecture narrative

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Update the exclude pattern and step 4**

In `README.md` "Running the lecture", replace the old exclude pattern `/lab/docs/{IT-*,Mitarbeiter*,Projekt-*,*_2025*}` with `/lab/docs/{IT-*,Projekt-*,*_2025*}`, and reword step 4 (the reveal) to name **two** outdated duplicates — `Reisekosten-Richtlinie_2023.pdf` and `Mitarbeiterhandbuch_2022.pdf` — kept by the pattern "the undated IT guide and Excel plus everything from 2025". Note q09's budget trap as the sharpest example.

- [ ] **Step 2: Mark the metrics table as pending re-measurement**

In the "Running the lecture" metrics table, replace the body rows with a note: "Re-measured 2026-11-28 for the harder corpus — numbers filled by Task 7." (Task 7 fills them.)

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: lecture flow excludes two stale duplicates"
```

---

### Task 7: Rebuild corpus, verify, and measure the new delta

**Files:**
- Modify: `README.md` (fill metrics), extraction fixtures under `corpus/out/extract/` if committed

- [ ] **Step 1: Ensure the PoC stack is up**

Run: `grep '^LAB_MODE=' .env` → expect `LAB_MODE=poc`. If not, `source scripts/lib.sh && set_env_value LAB_MODE poc && ./setup.sh`.

- [ ] **Step 2: Rebuild and verify the corpus against the live stack**

Run: `./corpus/build.sh`
Expected: all verifier checks pass (including the new #5 handbook-version checks); the six files are copied into `lab/docs/`. If n8n lost its bind mount after `lab/` changed, `compose restart n8n` and re-run.

- [ ] **Step 3: Run the full test suite**

Run: `./run-tests.sh`
Expected: all suites green.

- [ ] **Step 4: Measure the RAG delta**

Run: `./check.sh --rag`
Expected: `0 failed`. Record the printed metrics table (naive vs simple+fixes vs docling). Confirm naive is now visibly worse (more wrong answers / lower top-1) and the fixed states recover.

- [ ] **Step 5: Fill the README metrics table**

Put the measured numbers into `README.md` "Running the lecture", labelled "mock LLM (PoC) — correctness/faithfulness to be confirmed on the tower against the real model".

- [ ] **Step 6: Commit**

```bash
git add README.md corpus/out
git commit -m "docs: measured naive→optimized delta on the harder corpus (PoC stand-in)"
```

- [ ] **Step 7: Re-index student accounts (so the new docs are live)**

The new `lab/docs` is served to n8n automatically, but existing per-account Qdrant indexes are stale. Note for the instructor (not a code change): each account re-runs **01 Index** in the lecture; `./check.sh` still passes without re-indexing.

---

## Verification (whole plan)

- `./run-tests.sh` green.
- `./corpus/build.sh` passes every planned-problem check, including the new handbook-version checks.
- `./check.sh --rag` → `0 failed`, with the metrics table showing a clear naive→optimized improvement.
- `grep -rn 'Mitarbeiterhandbuch\.pdf\|DOCS_WITHOUT_2023\|exclude_2023' provisioner corpus workflows README.md` returns nothing (rename complete).

## Notes / caveats

- **Check-gate strategy (spec §5):** the existing gates in `run_rag_check` are comparative — `hits()` asserts optimized ≥ 7/8 **and** > naive, `noise()` asserts optimized < ½·naive, correctness/q09 are WARN-only. These already express the delta and are kept as-is. We deliberately do **not** add a hard "naive ≤ 5/8" absolute gate: with the PoC stand-in it would be flaky, and on the real model it could fail the check even though the pipeline is correct. The naive degradation is shown in the printed metrics table (for the lecture), not asserted. This satisfies §5 while honouring its "prefer comparative over absolute" guidance.
- Correctness/faithfulness are measured with the 1.5 B PoC stand-in and are provisional; the real swing is confirmed on the tower against `gpt-4o`, then the README numbers are updated.
- Keep the `check --rag` loop count low — it is slow (80–270 s/run). Fix extraction problems via `./corpus/build.sh` (fast, offline) before spending a `check --rag` pass.
