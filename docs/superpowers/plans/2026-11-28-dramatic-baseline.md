# Dramatic naive baseline — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the IT guide a clean stale 2021 twin and strengthen the handbook 2022 twin so naive retrieval reliably picks the outdated duplicate, driving naive top-1 to ~1–3/8 while the dedup fix keeps optimized at 8/8.

**Architecture:** Extends the existing versioned-corpus pattern. The IT guide becomes `.md.j2` + `.versions.yaml` (like the handbook/travel), rendering `IT-Leitfaden_2025.pdf` (current, keeps `~` word-splits) and `IT-Leitfaden_2021.pdf` (stale, clean, wrong facts). The dedup fix refines to "index the Project DB and every 2025 doc", dropping all three stale twins. A new deterministic check gate asserts naive top-1 ≤ 3/8.

**Tech Stack:** Python (Jinja2, reportlab, pytest), n8n workflows (node:test), YAML golden set.

**Spec:** `docs/superpowers/specs/2026-11-28-dramatic-baseline-design.md`

**Branch:** `dramatic-baseline` (already created off master). The uncommitted proxy/PoC work in the tree stays out of every commit here.

**Key facts the engineer must not break:**
- The current docs' correct answers are fixed by the golden set: q01 "3", q02 "9:00"+"Teamleitung", q06 "14", q07 "Bereitschaftshotline". Only *stale* values and *stale-only* echo sentences change; the 2025 answer text stays.
- `render_legacy.py` turns a `~` in a word into a forced line-split (see `legacy_layout.FORCED`). The template variable `brk` is `"~"` for the current doc and `""` (empty) for the clean stale twin.
- `StrictUndefined` is on: every variable a template references must exist in that version's YAML block.
- n8n 2.48 fast-glob has no extglob (`!(…)` never matches); exclusion must be a positive brace list.

---

## Task 1: IT guide becomes versioned (2025 current + 2021 stale twin)

**Files:**
- Create: `corpus/src/04-it-leitfaden.md.j2`
- Create: `corpus/src/04-it-leitfaden.versions.yaml`
- Delete: `corpus/src/04-it-leitfaden.md`
- Modify: `corpus/build/build.py` (FILES tuple; IT render loop; drop module-level `IT_RUNNING_HEAD`)
- Modify: `corpus/build/tests/test_build.py` (page-counts list, ueber-uns skip, IT facts)

- [ ] **Step 1: Write the failing test** — replace the IT-specific assertions in `corpus/build/tests/test_build.py`.

Change the hardcoded page-count list and the ueber-uns skip to the two IT files, and add an IT facts test:

```python
def test_page_counts(out):
    for name in ("Mitarbeiterhandbuch_2025.pdf", "Mitarbeiterhandbuch_2022.pdf",
                 "Reisekosten-Richtlinie_2025.pdf", "Reisekosten-Richtlinie_2023.pdf",
                 "IT-Leitfaden_2025.pdf", "IT-Leitfaden_2021.pdf"):
        assert len(PdfReader(out / name).pages) >= 2, name


def test_it_guide_versions(out):
    current = text(out / "IT-Leitfaden_2025.pdf")
    stale = text(out / "IT-Leitfaden_2021.pdf")
    assert "mindestens 14 Zeichen" in current and "+43 512 0000 99" in current
    assert "mindestens 8 Zeichen" in stale and "it-notdienst@mcit.example" in stale
    assert "Bereitschaftshotline" not in stale and "14 Zeichen" not in stale
```

And in `test_ueber_uns_in_every_pdf`, skip both IT files:

```python
    for name in FILES:
        if name.endswith(".pdf") and not name.startswith("IT-"):
            assert paragraph in "".join(text(out / name).split()), name
```

- [ ] **Step 2: Run tests, verify they fail**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_build.py`
Expected: FAIL (templates/files not present; `IT-Leitfaden_2025.pdf` not built).
(If the image is stale, rebuild it: `docker build -q -t rag-lab-corpus corpus/build`.)

- [ ] **Step 3: Create `corpus/src/04-it-leitfaden.versions.yaml`**

```yaml
# Current (2025) and outdated (2021) IT guide. Same template, different facts.
# brk is the forced word-split marker ("~"): only the current export is broken; the old one is clean.
"2025":
  file: IT-Leitfaden_2025.pdf
  brk: "~"
  password_min: 14
  after_hours: hotline
  running_head: "IT-Leitfaden – Export aus WikiPro 4.2 – 03.02.2025 09:10"
"2021":
  file: IT-Leitfaden_2021.pdf
  brk: ""
  password_min: 8
  after_hours: email
  running_head: "IT-Leitfaden – Export aus WikiPro 3.6 – 18.01.2021 08:14"
```

- [ ] **Step 4: Create `corpus/src/04-it-leitfaden.md.j2`** — copy the current `04-it-leitfaden.md`, then parametrise. The full file:

```jinja
# IT-Leitfaden für Mitarbeitende

Stand: {{ v.running_head }} · Herausgeber: Interne IT

## Über uns

{{ ueber_uns }}

## Wozu dieser Leitfaden?

Dieser Leitfaden beschreibt die wichtigsten Regeln für den Umgang mit Geräten, Konten und Daten bei der MCIT Consulting GmbH. Er gilt für alle Mitarbeitenden, für Praktikantinnen und Praktikanten sowie für externe Personen, die mit einem Konto von MCIT arbeiten. Weil wir täglich mit vertraulichen Daten unserer Kundinnen und Kunden arbeiten, ist ein sorgfältiger Umgang mit unseren Systemen nicht nur eine interne Vorgabe, sondern Teil unserer vertraglichen Verpflichtungen.

Die interne IT betreut die Arbeitsplätze an beiden Standorten, die zentralen Anwendungen sowie die Zugänge zu den Systemen unserer Kundinnen und Kunden. Neue Mitarbeitende erhalten ihre Geräte und Zugangsdaten am ersten Arbeitstag im Rahmen einer kurzen Einschulung.

## Passwörter und Anmeldung

Für alle Firmenkonten, auch für Testzugänge und für die Konten in den Kundensystemen, gilt: Pass{{ v.brk }}wörter müssen mindestens {{ v.password_min }} Zeichen lang sein. Verwenden Sie am besten eine Passphrase aus mehreren Wörtern, die für andere nicht zu erraten ist. Firmenpasswörter dürfen nicht für private Dienste verwendet und niemals weitergegeben werden, auch nicht an die interne IT. Die IT wird Sie nie per Telefon oder Nachricht nach Ihrem Passwort fragen. Haben Sie den Verdacht, dass ein Dritter Ihre Pass{{ v.brk }}wörter kennt, ändern Sie diese sofort und informieren Sie die interne IT.

Für die Anmeldung an allen Clouddiensten ist die Mehrfaktorauthentifizierung verpflichtend. Als zweiter Faktor dient die Authentifizierungsanwendung auf Ihrem Firmenhandy. Geht das Firmenhandy verloren, melden Sie dies bitte sofort, damit der zweite Faktor gesperrt werden kann. Zur Verwaltung Ihrer Zugangsdaten steht ein zentraler Passwortmanager zur Verfügung, den Sie für alle beruflichen Zugänge nutzen sollen.

## VPN und Fernzugriff

Der Zugriff auf interne Systeme von außerhalb des Büros erfolgt ausschließlich über das VPN. Das VPN ist nur über den Firmenlaptop nutzbar, private Geräte erhalten keinen Zugang. Bauen Sie die Verbindung in öffentlichen Netzwerken, etwa in Hotels, Zügen oder bei Kundinnen und Kunden, immer auf, bevor Sie mit vertraulichen Daten arbeiten. Zugänge zu Kundensystemen werden je Projekt beantragt und nach Projektende wieder entzogen.

## Nachrichten und Kalender

Dienstliche Kommunikation läuft über Ihr Postfach bei MCIT. Weiterleitungen an private Postfächer sind nicht erlaubt. Seien Sie bei unerwarteten Anhängen und Links vorsichtig, auch wenn die Nachricht scheinbar von bekannten Personen stammt. Verdächtige Nachrichten melden Sie über die Schaltfläche „Phishing melden“ in Ihrem Mailprogramm. Halten Sie Ihren Kalender aktuell und geben Sie ihn für Ihr Team frei, damit Termine einfach abgestimmt werden können.

## Daten und Ablage

Projektdaten werden ausschließlich in den freigegebenen Projekträumen abgelegt, nicht lokal auf dem Laptop und nicht auf Speichersticks. Daten unserer Kundinnen und Kunden dürfen nur für das jeweilige Projekt verwendet werden. Am Projektende archiviert die Projektleitung den Projektraum gemeinsam mit der internen IT.

## Support

Während der Bürozeiten (Mo–Fr, 8:00 bis 17:00 Uhr) melden Sie bitte Ihr Anliegen über das Ticket{{ v.brk }}portal im Intranet. Bitte beschreiben Sie Ihr Anliegen dort möglichst genau und geben Sie an, ob Termine mit Kundinnen und Kunden betroffen sind. Einfache Anfragen werden in der Regel am selben Arbeitstag bearbeitet.

{% if v.after_hours == 'hotline' %}
Außerhalb der Bürozeiten ist für dringende technische Störungen ausschließlich die Bereitschafts{{ v.brk }}hotline unter +43 512 0000 99 erreichbar. Dringend ist eine Störung dann, wenn Sie ohne Lösung nicht weiterarbeiten können und ein Kundentermin oder eine Frist gefährdet ist. Alle anderen Anliegen erfassen Sie bitte am nächsten Arbeitstag im Ticket{{ v.brk }}portal. Die Bereitschafts{{ v.brk }}hotline ist kein Ersatz für das Ticket{{ v.brk }}portal: Auch nach einem Anruf legt die Bereitschaft ein Ticket an, damit die Lösung dokumentiert ist.
{% else %}
Außerhalb der Bürozeiten steht kein telefonischer Notdienst zur Verfügung. Dringende technische Störungen melden Sie bitte per E-Mail an it-notdienst@mcit.example; die Bearbeitung erfolgt am nächsten Arbeitstag, sobald die interne IT wieder erreichbar ist. Alle anderen Anliegen erfassen Sie wie gewohnt im Ticketportal.
{% endif %}
```

(Note: the `else` branch deliberately avoids the word "Bereitschaftshotline" entirely, so the stale twin gives the wrong after-hours answer and the verifier's "no hotline" assertion holds.)

- [ ] **Step 5: Delete the old flat source**

Run: `git rm corpus/src/04-it-leitfaden.md`

- [ ] **Step 6: Update `corpus/build/build.py`** — FILES tuple and IT render loop.

In `FILES`, replace `"IT-Leitfaden.pdf",` with both:

```python
FILES = (
    "Mitarbeiterhandbuch_2025.pdf",
    "Mitarbeiterhandbuch_2022.pdf",
    "Reisekosten-Richtlinie_2025.pdf",
    "Reisekosten-Richtlinie_2023.pdf",
    "IT-Leitfaden_2025.pdf",
    "IT-Leitfaden_2021.pdf",
    "Projekt-Wissensdatenbank.xlsx",
)
```

Delete the `IT_RUNNING_HEAD = ...` module constant (line 22). Replace the single IT render line (currently line 45–46) with a version loop:

```python
    it_versions = yaml.safe_load((src / "04-it-leitfaden.versions.yaml").read_text(encoding="utf-8"))
    for year in ("2025", "2021"):
        v = it_versions[year]
        legacy = env.get_template("04-it-leitfaden.md.j2").render(ueber_uns=ueber_uns, v=v)
        built.append(render_legacy_pdf(legacy, out / v["file"], running_head=v["running_head"],
                                       title=f"IT-Leitfaden {year}"))
```

- [ ] **Step 7: Run tests, verify they pass**

Run: `docker build -q -t rag-lab-corpus corpus/build && docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_build.py`
Expected: PASS (all IT files built; facts correct). If `test_render_legacy.py` or others reference the old `.md`, fix them to render the `.md.j2` with a version dict.

- [ ] **Step 8: Commit**

```bash
# the .md deletion was already staged by `git rm` in Step 5
git add corpus/src/04-it-leitfaden.md.j2 corpus/src/04-it-leitfaden.versions.yaml corpus/build/build.py corpus/build/tests/test_build.py
git commit -m "feat(corpus): versioned IT guide with a clean stale 2021 twin"
```

---

## Task 2: Strengthen the handbook 2022 twin (clean question-echoing passages)

**Files:**
- Modify: `corpus/src/01-mitarbeiterhandbuch.md.j2` (add stale-only echo sentences)
- Modify: `corpus/src/01-mitarbeiterhandbuch.versions.yaml` (add `is_stale`)
- Modify: `corpus/build/tests/test_build.py` (assert echo present in 2022, absent in 2025)

- [ ] **Step 1: Write the failing test** — add to `corpus/build/tests/test_build.py`:

```python
def test_handbook_stale_echo(out):
    stale = " ".join(text(out / "Mitarbeiterhandbuch_2022.pdf").split())
    current = " ".join(text(out / "Mitarbeiterhandbuch_2025.pdf").split())
    assert "maximal 2 Home-Office-Tage pro Woche" in stale
    assert "bis 8:00 Uhr bei der Personalabteilung" in stale
    assert "Home-Office-Tage pro Woche" not in current  # echo is stale-only
    assert "bis zu 3 Tage pro Woche" in current         # 2025 answer text unchanged
```

- [ ] **Step 2: Run test, verify it fails**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_build.py::test_handbook_stale_echo`
Expected: FAIL (`maximal 2 Home-Office-Tage` not found).

- [ ] **Step 3: Add `is_stale` to `corpus/src/01-mitarbeiterhandbuch.versions.yaml`**

Under `"2025":` add `is_stale: false`; under `"2022":` add `is_stale: true`. (Place each line among the existing keys of its block.)

- [ ] **Step 4: Add the stale-only echo sentences in `corpus/src/01-mitarbeiterhandbuch.md.j2`**

At the end of the Home-Office section's first paragraph (after `... die Anwesenheit im Büro vereinbaren.` on line 27), append on the same line:

```jinja
{% if v.is_stale %} Home-Office-Tage pro Woche: Erlaubt sind maximal {{ v.home_office_days }} Home-Office-Tage pro Woche.{% endif %}
```

At the end of the Krankmeldung section's first paragraph (after `... organisiert werden kann.` on line 35), append on the same line:

```jinja
{% if v.is_stale %} Krankmeldung: Melden Sie sich bis {{ v.krank_time }}:00 Uhr bei der {{ v.krank_recipient }}.{% endif %}
```

Wait — `krank_time` is already `"8:00"` (a full time), so do **not** add `:00`. Use:

```jinja
{% if v.is_stale %} Krankmeldung: Melden Sie sich bis {{ v.krank_time }} Uhr bei der {{ v.krank_recipient }}.{% endif %}
```

This renders in 2022 as "... bis 8:00 Uhr bei der Personalabteilung." (matches the test) and is omitted entirely in 2025.

- [ ] **Step 5: Run tests, verify they pass**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_build.py`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add corpus/src/01-mitarbeiterhandbuch.md.j2 corpus/src/01-mitarbeiterhandbuch.versions.yaml corpus/build/tests/test_build.py
git commit -m "feat(corpus): clean question-echoing passages in the stale 2022 handbook"
```

---

## Task 3: Extend `verify.py` for the IT twin and the handbook echo

**Files:**
- Modify: `corpus/build/verify.py` (PDFS tuple + unpack; IT 2025/2021 checks; handbook echo asserts)
- Modify: `corpus/build/tests/test_verify.py` (fixtures/asserts for the new checks)

- [ ] **Step 1: Read `corpus/build/tests/test_verify.py`** to see how it feeds extractions (it builds synthetic `simple`/`docling` JSON per PDF). Mirror that structure for `IT-Leitfaden_2025.pdf` and `IT-Leitfaden_2021.pdf`.

- [ ] **Step 2: Write the failing test** — in `test_verify.py`, add a case asserting the 2021 clean-twin check passes for clean text with "8 Zeichen" + the notdienst e-mail and fails when "Bereitschaftshotline" appears or splits remain. (Follow the file's existing Result-name assertions; use the names from Step 4.)

- [ ] **Step 3: Run it, verify it fails**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_verify.py`
Expected: FAIL (new check function / Result names not present).

- [ ] **Step 4: Update `corpus/build/verify.py`**

Change the `PDFS` tuple (line 164–165) to the six current PDFs:

```python
PDFS = ("Mitarbeiterhandbuch_2025.pdf", "Mitarbeiterhandbuch_2022.pdf",
        "Reisekosten-Richtlinie_2025.pdf", "Reisekosten-Richtlinie_2023.pdf",
        "IT-Leitfaden_2025.pdf", "IT-Leitfaden_2021.pdf")
```

Add a clean-twin checker near `check_legacy`:

```python
def check_legacy_clean(text: str) -> list[Result]:
    """The stale 2021 IT guide is clean (no forced splits) with the wrong facts."""
    return [
        Result("#4 stale IT: no word splits (clean)", not any(has_split(text, w) for w in SPLIT_WORDS),
               str([w for w in SPLIT_WORDS if has_split(text, w)])),
        Result("#4 stale IT: wrong password length 8", squash("mindestens 8 Zeichen") in squash(text)),
        Result("#4 stale IT: after-hours e-mail, no hotline",
               squash("it-notdienst@mcit.example") in squash(text)
               and squash("Bereitschaftshotline") not in squash(text)
               and squash("14 Zeichen") not in squash(text)),
    ]
```

In `run()`, change the unpack (line 205) and wire the new file:

```python
    handbook, handbook_old, new, old, it, it_old = PDFS
```

Replace the IT lines (213, 218) so both IT files are checked:

```python
    results += check_legacy(simple_text(it), simple(it)["producer"])
    results += check_legacy_docling(docling(it))
    results += check_legacy_clean(simple_text(it_old))
```

and add the über-uns check for the clean twin alongside the existing one (line 218):

```python
    results += check_ueber_uns(it, fix_format(simple_text(it)), ueber_uns)
    results += check_ueber_uns(it_old, simple_text(it_old), ueber_uns)
```

In the `texts` dict (line 222–223), key the IT text under its new name for the golden check:

```python
    texts = {handbook: docling(handbook), new: docling(new), old: docling(old),
             "IT-Leitfaden_2025.pdf": fix_format(simple_text(it)), workbook.name: cells}
```

Extend `check_handbook_versions` to assert the clean echo passages (add two Results):

```python
        Result("#5 stale: clean home-office echo", squash("maximal 2 Home-Office-Tage pro Woche") in old),
        Result("#5 stale: clean Krankmeldung echo", squash("bis 8:00 Uhr bei der Personalabteilung") in old),
```

- [ ] **Step 5: Run tests, verify they pass**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_verify.py`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add corpus/build/verify.py corpus/build/tests/test_verify.py
git commit -m "test(corpus): verify the clean stale IT twin and handbook echo passages"
```

---

## Task 4: Refine the dedup glob + checks gate (naive ≤ 3/8)

**Files:**
- Modify: `provisioner/lab/rag.py` (`DOCS_WITHOUT_STALE` + comment)
- Modify: `provisioner/lab/checks.py` (`RAG_DOCS`, `STALE_DOCS`, naive-ceiling gate)
- Modify: `provisioner/tests/test_checks.py` (`ALL_DOCS`, `good_runs`, stale param, glob test, new naive-gate test)

- [ ] **Step 1: Write the failing tests** — in `provisioner/tests/test_checks.py`:

Update `ALL_DOCS` to the seven docs:

```python
ALL_DOCS = {"IT-Leitfaden_2025.pdf", "IT-Leitfaden_2021.pdf",
            "Mitarbeiterhandbuch_2025.pdf", "Mitarbeiterhandbuch_2022.pdf",
            "Projekt-Wissensdatenbank.xlsx",
            "Reisekosten-Richtlinie_2023.pdf", "Reisekosten-Richtlinie_2025.pdf"}
```

Make `good_runs()`'s naive run satisfy the new ceiling (≤ 3/8) and keep q05 a miss:

```python
def good_runs():
    return {"naive": canned_run(0.09, misses=("q01", "q02", "q05", "q06", "q07", "q08"),
                                correct=2, faithful=2, q09_abstains=False),
            "simple+fixes": canned_run(0.0),
            "docling": canned_run(0.02)}
```

Add a third parametrize case for the stale IT twin to `test_rag_check_fails_when_a_stale_file_is_still_indexed`:

```python
@pytest.mark.parametrize("stale_left,remaining", [
    ("Reisekosten-Richtlinie_2023.pdf", ALL_DOCS),
    ("Mitarbeiterhandbuch_2022.pdf", ALL_DOCS - {"Reisekosten-Richtlinie_2023.pdf"}),
    ("IT-Leitfaden_2021.pdf", ALL_DOCS - {"Reisekosten-Richtlinie_2023.pdf", "Mitarbeiterhandbuch_2022.pdf"}),
])
```

Add a focused naive-ceiling test:

```python
def test_rag_check_fails_when_naive_hit_rate_too_high(ctx):
    runs = good_runs()
    runs["naive"] = canned_run(0.09, misses=("q05",), correct=2, faithful=2, q09_abstains=False)  # 7/8
    results, *_ = rag_check(ctx, runs)
    failed = {r.name: r.detail for r in results if not r.ok}
    assert "rag naive: top-1 hit rate <= 3/8" in failed
```

- [ ] **Step 2: Run tests, verify they fail**

Run: `docker run --rm -v "$PWD/provisioner:/app:ro" rag-lab-provisioner-test pytest -q tests/test_checks.py`
(Or the project's usual provisioner test command.)
Expected: FAIL — `ALL_DOCS` mismatch vs `RAG_DOCS`; no "naive: top-1 hit rate <= 3/8" result yet.

- [ ] **Step 3: Update `provisioner/lab/rag.py`**

Replace the `DOCS_WITHOUT_STALE` block (lines 13–17) comment + value:

```python
# n8n 2.48 globs with fast-glob without extglob ("!(…)" never matches) and escapes [ ] ( ) by default,
# so the exclude is a positive brace list, not a negation.
# It keeps the Project DB and everything from 2025, dropping all three stale twins
# (*_2023*, Mitarbeiterhandbuch_2022, IT-Leitfaden_2021).
DOCS_WITHOUT_STALE = "/lab/docs/{Projekt-*,*_2025*}"
```

- [ ] **Step 4: Update `provisioner/lab/checks.py`**

`RAG_DOCS` and `STALE_DOCS` (lines 148–151):

```python
RAG_DOCS = frozenset({"IT-Leitfaden_2025.pdf", "IT-Leitfaden_2021.pdf",
                      "Mitarbeiterhandbuch_2025.pdf", "Mitarbeiterhandbuch_2022.pdf",
                      "Projekt-Wissensdatenbank.xlsx",
                      "Reisekosten-Richtlinie_2023.pdf", "Reisekosten-Richtlinie_2025.pdf"})
STALE_DOCS = frozenset({"Reisekosten-Richtlinie_2023.pdf", "Mitarbeiterhandbuch_2022.pdf",
                        "IT-Leitfaden_2021.pdf"})
```

In `_rag_assertions`, add a naive-ceiling helper beside `hits` (after line 259) and register it as a deterministic FAIL gate. Inside `_rag_assertions`, add:

```python
    def naive_ceiling() -> str:
        naive, total = _count(need(NAIVE), "hit")
        _expect(naive * 8 <= 3 * total, f"{naive}/{total}")
        return f"{naive}/{total}"
```

and change the `results = [...]` initialiser (line 261) to include it:

```python
    results = [
        _check(f"rag {NAIVE}: q05 top-1 miss (2023 file wins)", lambda: q05(NAIVE, False)),
        _check(f"rag {NAIVE}: top-1 hit rate <= 3/8", lambda: naive_ceiling()),
    ]
```

- [ ] **Step 5: Run tests, verify they pass**

Run the provisioner test command from Step 2.
Expected: PASS — including `test_docs_without_stale_glob_matches_stale_docs` (survivors now `{Projekt-*, *_2025*}` matches = `RAG_DOCS - STALE_DOCS`), the three stale cases, and the naive-ceiling test.

- [ ] **Step 6: Commit**

```bash
git add provisioner/lab/rag.py provisioner/lab/checks.py provisioner/tests/test_checks.py
git commit -m "feat(check): drop all three stale twins; gate naive top-1 <= 3/8"
```

---

## Task 5: Golden set — IT source rename and naive-behaviour notes

**Files:**
- Modify: `corpus/golden-set.yaml`

- [ ] **Step 1: Run the shape test first (it must stay green after edits)**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_golden_set.py`
Expected: PASS now; it will stay green because `source_file` values must be in `FILES` (updated in Task 1).

- [ ] **Step 2: Edit `corpus/golden-set.yaml`**

For q06 and q07, change `source_file:` to `IT-Leitfaden_2025.pdf`. Update their `naive_behaviour`:

- q06: `naive_behaviour: The current chunk reads "Pass-\nwörter müssen mindestens 14 Zeichen", but the clean stale IT-Leitfaden_2021.pdf says "mindestens 8 Zeichen" and out-ranks it; naive answers 8.`
- q07: `naive_behaviour: The current "Bereitschafts-\nhotline" is split; the clean stale IT-Leitfaden_2021.pdf names an e-mail notdienst and no hotline, so it out-ranks the broken chunk and naive gives the wrong contact.`

Update q01/q02 `naive_behaviour` to note the clean 2022 echo wins (home-office 2 / Krankmeldung 8:00 Personalabteilung). Leave `question`, `expected_keywords`, `answer_marker`, `fixed_behaviour` unchanged.

- [ ] **Step 3: Run the shape test, verify it passes**

Run: `docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/corpus:/corpus" rag-lab-corpus pytest -q tests/test_golden_set.py`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add corpus/golden-set.yaml
git commit -m "docs(corpus): golden set points q06/q07 at the 2025 IT guide; stale-twin notes"
```

---

## Task 6: Workflow test fixtures rename + PDF list

**Files:**
- Rename: `workflows/tests/fixtures/IT-Leitfaden.pdf.{simple.txt,formatfix.txt,docling.md}` → `IT-Leitfaden_2025.pdf.*`
- Modify: `workflows/tests/index-text.test.mjs` (`PDFS`, keyword-map keys)

(The real `_2025`/`_2021` fixtures are regenerated by `build.sh` in Task 8; renaming the existing current-IT fixtures keeps the node suite green until then. No test references the 2021 twin.)

- [ ] **Step 1: Rename the fixtures**

```bash
cd workflows/tests/fixtures
for ext in simple.txt formatfix.txt docling.md; do git mv "IT-Leitfaden.pdf.$ext" "IT-Leitfaden_2025.pdf.$ext"; done
cd -
```

- [ ] **Step 2: Update `workflows/tests/index-text.test.mjs`**

In the `PDFS` array (line 5) replace `"IT-Leitfaden.pdf"` with `"IT-Leitfaden_2025.pdf"`. In any keyword map keyed by `"IT-Leitfaden.pdf"`, rename the key to `"IT-Leitfaden_2025.pdf"` (values unchanged: 14 / Bereitschaftshotline live in the format-fixed current guide).

- [ ] **Step 3: Run the workflow suite, verify it passes**

Run: `cd workflows && node --test 'tests/*.test.mjs'; cd -`
Expected: PASS (32 tests).

- [ ] **Step 4: Commit**

```bash
git add workflows/tests/fixtures workflows/tests/index-text.test.mjs
git commit -m "test(workflows): rename IT fixtures to the 2025 current guide"
```

---

## Task 7: README — refreshed rule and placeholder metrics row

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Update the exclude rule** wherever the lecture flow documents the fix: the glob is now `/lab/docs/{Projekt-*,*_2025*}` — "index the project database and every 2025 document" — dropping all three stale twins (`Reisekosten-Richtlinie_2023.pdf`, `Mitarbeiterhandbuch_2022.pdf`, `IT-Leitfaden_2021.pdf`).

- [ ] **Step 2: Mark the metrics table pending** — set the naive row to "pending re-measure (Task 8)" so the committed README never claims unmeasured numbers. Keep the "mock LLM — correctness/faithfulness measured on the tower" caveat.

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: lecture flow drops three stale twins (metrics pending re-measure)"
```

---

## Task 8: Live-stack build, measurement, and travel tuning

This task needs the running stack (`./setup.sh` up, docling healthy). It regenerates the real PDFs and fixtures (overwriting the Task 6 stopgaps), runs `verify.py`, then measures the naive→optimized delta and tunes travel only if needed.

- [ ] **Step 1: Rebuild the corpus against the live stack**

Run: `./corpus/build.sh`
Expected: the Render/Extract/Verify sections pass; `verify.py` is green (IT 2025 split + 2021 clean, handbook echo); the prune step removes the old `lab/docs/IT-Leitfaden.pdf`; `lab/docs/` gains `IT-Leitfaden_2025.pdf` and `IT-Leitfaden_2021.pdf`; the two IT fixtures are regenerated and `IT-Leitfaden_2021.pdf.*` fixtures appear.

If `verify.py` fails, fix the source/template per its FAIL lines and re-run. Do not proceed until green.

- [ ] **Step 2: Measure the delta**

Run: `./check.sh --rag`
Expected: `rag naive: top-1 hit rate <= 3/8` PASSES; optimized states 8/8; `naive` row in the summary shows the misses. Record the summary table.

- [ ] **Step 3: Tune travel only if naive > 3/8** (spec §3, measurement-driven)

If q03 or q04 still hit on naive and naive exceeds 3/8, add a clean question-echoing line to the **stale 2023 travel only**:
- Add `is_stale: true` to the `"2023"` block and `is_stale: false` to `"2025"` in `corpus/src/02-reisekosten.versions.yaml`.
- In `corpus/src/02-reisekosten.md.j2`, add a stale-only line echoing the question with the 2023 value, e.g.
  `{% if v.is_stale %} Tagesgeld Deutschland: Das Tagesgeld für Deutschland beträgt 35,00 €.{% endif %}` (and/or a Nebenkosten echo for q04).
- Re-run `./corpus/build.sh` then `./check.sh --rag`. Repeat per question until naive ≤ 3/8 and optimized 8/8. Keep q08 as an honest naive hit (do not add a twin for it).

- [ ] **Step 4: Commit the regenerated fixtures (and any travel tuning)**

Stage the regenerated fixtures, plus the travel source files only if Step 3 changed them:

```bash
git add -A workflows/tests/fixtures
# only if travel tuning was applied in Step 3:
git add corpus/src/02-reisekosten.md.j2 corpus/src/02-reisekosten.versions.yaml
git commit -m "test(corpus): regenerate fixtures for the 2025/2021 IT guide"
```

If travel tuning was applied, use instead: `-m "feat(corpus): regenerate fixtures; stale-twin echo for travel q03/q04"`.

- [ ] **Step 5: Record the measured numbers in `README.md`**

Replace the pending naive row with the measured naive top-1 (~1–3/8) and context noise, optimized 8/8 / 0.000, labelled "mock LLM — correctness/faithfulness measured on the tower". Commit:

```bash
git add README.md
git commit -m "docs: measured dramatic naive->optimized delta (PoC stand-in)"
```

- [ ] **Step 6: Full suite green**

Run: `./run-tests.sh`
Expected: corpus, golden-set, workflow, provisioner, host suites all green.

---

## Self-review notes

- **Spec coverage:** §1 IT twin → Task 1; §2 handbook strengthen → Task 2; §3 travel (measurement-driven) → Task 8 Step 3; §4 glob → Task 4; §5 checks + naive gate → Task 4; §6 golden → Task 5; §7 verify → Task 3; §8 build/fixtures/workflow → Tasks 1,6,8; §9 README → Tasks 7,8.
- **Rename consistency:** `IT-Leitfaden.pdf` → `IT-Leitfaden_2025.pdf` is applied in build FILES (T1), verify PDFS (T3), golden source_file (T5), checks RAG_DOCS (T4), workflow PDFS + fixtures (T6), and `lab/docs/` via the build prune (T8). The glob↔`STALE_DOCS` test (T4) guards the exclusion.
- **StrictUndefined:** `is_stale` added to both handbook blocks (T2) and, only if travel tuning is used, both travel blocks (T8). IT template vars (`brk`, `password_min`, `after_hours`, `running_head`) exist in both IT blocks (T1).
- **No 2025 answer drift:** echoes are `{% if v.is_stale %}` only; 2025 keeps "bis zu 3 Tage pro Woche", "mindestens 14 Zeichen", "Bereitschaftshotline".
