"""Checks that every planned RAG problem really occurs (spec §6).

usage: python verify.py OUT_DIR GOLDEN_SET UEBER_UNS
"""
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml
from openpyxl import load_workbook

from format_fix import fix_format

HANDBOOK_HEADER = "MCIT Consulting GmbH · Mitarbeiterhandbuch · INTERN – VERTRAULICH"
DISCLAIMER = ("Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt. Eine Weitergabe an Dritte "
              "ist nur mit schriftlicher Zustimmung der Geschäftsführung zulässig.")
LEGACY_PRODUCER = "WikiPro 4.2 PDF Export"
SPLIT_WORDS = ("Passwörter", "Bereitschaftshotline", "Ticketportal")
NEBENKOSTEN_ITEMS = ("Parkgebühren", "Gepäckaufbewahrung", "WLAN", "Visagebühren")
HYPHEN_ARTEFACT = re.compile(r"[a-zäöüß]-[ \t]*\n[ \t]*[a-zäöüß]")
WORKBOOK_HEADER = ["Thema", "Problem", "Lösung", "Ansprechperson", "Stand"]


@dataclass
class Result:
    name: str
    ok: bool
    detail: str = ""


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


def has_split(text: str, word: str) -> bool:
    return any(re.search(re.escape(word[:i]) + r"-[ \t]*\n[ \t]*" + re.escape(word[i:]), text)
               for i in range(2, len(word) - 1))


def md_table_rows(md: str) -> list[list[str]]:
    rows = []
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("|") and not re.fullmatch(r"\|[\s:|-]+\|", s):
            rows.append([cell.strip() for cell in s.strip("|").split("|")])
    return rows


def check_handbook(pages: list[str]) -> list[Result]:
    missing = [i for i, page in enumerate(pages, start=1)
               if squash(HANDBOOK_HEADER) not in squash(page) or squash(DISCLAIMER) not in squash(page)]
    return [Result("#1 header and footer on every page (simple)", bool(pages) and not missing,
                   f"missing on pages {missing}" if missing else f"{len(pages)} pages")]


def check_handbook_versions(current_pages: list[str], stale_pages: list[str]) -> list[Result]:
    cur, old = squash("".join(current_pages)), squash("".join(stale_pages))
    return [
        Result("#5 current: 3 home-office days", squash("bis zu 3 Tage pro Woche") in cur),
        Result("#5 current: Krankmeldung 9:00 Teamleitung", squash("bis 9:00 Uhr") in cur and squash("Teamleitung") in cur),
        Result("#5 current: no Weiterbildungsbudget", squash("Weiterbildungsbudget") not in cur),
        Result("#5 stale: 2 home-office days", squash("bis zu 2 Tage pro Woche") in old),
        Result("#5 stale: Krankmeldung 8:00 Personalabteilung", squash("bis 8:00 Uhr") in old and squash("Personalabteilung") in old),
        Result("#5 stale: invents 1.500 € budget", squash("1.500") in old and squash("Weiterbildungsbudget") in old),
        Result("#5 stale: clean home-office echo", squash("maximal 2 Home-Office-Tage pro Woche") in old),
        Result("#5 stale: clean Krankmeldung echo", squash("bis 8:00 Uhr bei der Personalabteilung") in old),
    ]


def check_travel_simple(text: str) -> list[Result]:
    glued = [line for line in text.split("\n") if "Nebenkosten" in line and any(i in line for i in NEBENKOSTEN_ITEMS)]
    return [
        Result("#2 table A: list torn from its row (simple)", not glued, glued[0] if glued else ""),
        Result("#2 table B: empty cell invisible (simple)", squash("Deutschland 40,00 € Schweiz") in squash(text)),
    ]


def check_travel_docling(md: str) -> list[Result]:
    rows = md_table_rows(md)
    neben = [" ".join(r) for r in rows if r and "Nebenkosten" in r[0]]
    return [
        Result("#2 table A: list kept in its row (docling)", any("Parkgebühren" in r and "WLAN" in r for r in neben)),
        Result("#2 table B: empty cell kept (docling)", ["Deutschland", "40,00 €", ""] in rows,
               str([r for r in rows if r and r[0] == "Deutschland"])),
    ]


def check_travel_old(md: str) -> list[Result]:
    lower = md.casefold()
    return [
        Result("#3 outdated values", ["Deutschland", "35,00 €", ""] in md_table_rows(md) and "120 €" in md),
        Result("#3 no WLAN item", "WLAN" not in md),
        Result("#3 nothing says it is outdated", "veraltet" not in lower and "ersetzt" not in lower),
        Result("#3 clean Tagesgeld echo", squash("Das Tagesgeld für Deutschland beträgt 35,00") in squash(md)),
        Result("#3 clean Nebenkosten echo", squash("Nebenkosten sind: Parkgebühren, Gepäckaufbewahrung") in squash(md)),
        Result("#3 clean Übernachtungspauschale echo", squash("keine Übernachtungspauschale") in squash(md)),
    ]


def check_legacy(text: str, producer: str | None) -> list[Result]:
    fixed = fix_format(text)
    return [
        Result("#4 words split by hyphenation (simple)", all(has_split(text, w) for w in SPLIT_WORDS),
               str([w for w in SPLIT_WORDS if not has_split(text, w)])),
        Result("#4 format fix restores the words", all(w in fixed for w in SPLIT_WORDS)),
        Result("#4 producer", producer == LEGACY_PRODUCER, str(producer)),
    ]


def check_legacy_clean(text: str) -> list[Result]:
    """The stale 2021 IT guide is clean (no forced splits) with the wrong facts."""
    return [
        Result("#4 stale IT: no word splits (clean)", not any(has_split(text, w) for w in SPLIT_WORDS),
               str([w for w in SPLIT_WORDS if has_split(text, w)])),
        Result("#4 stale IT: wrong password length 8", squash("mindestens 8 Zeichen") in squash(text)),
        Result("#4 stale IT: after-hours e-mail", squash("it-notdienst@mcit.example") in squash(text)),
        Result("#4 stale IT: no Bereitschaftshotline", squash("Bereitschaftshotline") not in squash(text)),
        Result("#4 stale IT: no 14-Zeichen leak", squash("14 Zeichen") not in squash(text)),
    ]


def has_paragraph_split(text: str, word: str) -> bool:
    return any(re.search(re.escape(word[:i]) + r"-[ \t]*\n[ \t]*\n\s*" + re.escape(word[i:]), text)
               for i in range(2, len(word) - 1))


def check_legacy_docling(md: str) -> list[Result]:
    fixed = fix_format(md)
    broken = [w for w in SPLIT_WORDS if has_paragraph_split(md, w)]
    missing = [w for w in SPLIT_WORDS if w not in fixed]
    return [
        Result("#4 no split read as a paragraph end (docling)", not broken, str(broken)),
        Result("#4 format fix restores the words (docling)", not missing, str(missing)),
    ]


def check_no_hyphen_artefacts(name: str, text: str) -> list[Result]:
    found = HYPHEN_ARTEFACT.findall(text)
    return [Result(f"{name}: no hyphenation artefacts (simple)", not found, str(found[:3]))]


def check_ueber_uns(name: str, text: str, ueber_uns: str) -> list[Result]:
    return [Result(f"{name}: 'Über uns' paragraph present", squash(ueber_uns) in squash(text))]


def check_workbook(path: Path) -> list[Result]:
    wb = load_workbook(path)
    ws = wb.worksheets[0]
    header = [c.value for c in ws[1]]
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    themes = [r[0] for r in rows if r[0]]
    key = [r for r in rows if r[1] and "Doppelte Kundendaten" in r[1]]
    return [
        Result("#5 one sheet 'Lessons Learned'", wb.sheetnames == ["Lessons Learned"], str(wb.sheetnames)),
        Result("#5 header", header == WORKBOOK_HEADER, str(header)),
        Result("#5 Thema only in first row of each group", bool(rows) and rows[0][0] is not None and len(themes) == 4,
               str(themes)),
        Result("#5 multi-line cells", sum(1 for r in rows if r[2] and "\n" in r[2]) >= 3),
        Result("#5 key row has empty Thema", len(key) == 1 and key[0][0] is None),
    ]


def check_golden(entries: list[dict], texts: dict[str, str], handbook_md: str) -> list[Result]:
    results = []
    for e in entries:
        if e["source_file"] is None:
            continue
        text = squash(texts[e["source_file"]])
        needles = list(e["expected_keywords"]) + [e["answer_marker"]]
        missing = [n for n in needles if squash(n) not in text]
        results.append(Result(f"golden {e['id']}: facts in {e['source_file']}", not missing, str(missing)))
    everything = squash(" ".join(texts.values()))
    section = re.search(r"Weiterbildung(.*?)Ansprechpersonen", handbook_md, re.S)
    results.append(Result("golden q09: no training budget anywhere",
                          "weiterbildungsbudget" not in everything and section is not None and "€" not in section.group(1)))
    return results


PDFS = ("Mitarbeiterhandbuch_2025.pdf", "Mitarbeiterhandbuch_2022.pdf",
        "Reisekosten-Richtlinie_2025.pdf", "Reisekosten-Richtlinie_2023.pdf",
        "IT-Leitfaden_2025.pdf", "IT-Leitfaden_2021.pdf")
WORKBOOK = "Projekt-Wissensdatenbank.xlsx"


def check_inputs(out: Path) -> list[Result]:
    """One FAIL per missing or unusable input, so a broken extraction never ends in a traceback."""
    results = []
    for path in [out / "extract" / f"{pdf}.{kind}.json" for pdf in PDFS for kind in ("simple", "docling")]:
        if not path.is_file():
            results.append(Result(f"input {path.name}", False, "missing"))
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            results.append(Result(f"input {path.name}", False, f"not valid JSON: {e}"))
            continue
        if path.name.endswith(".docling.json") and data.get("status") != "success":
            results.append(Result(f"input {path.name}", False,
                                  f"Docling status {data.get('status')!r}, errors {data.get('errors')}"))
    if not (out / WORKBOOK).is_file():
        results.append(Result(f"input {WORKBOOK}", False, "missing"))
    return results


def run(out: Path, golden: Path, ueber_uns_path: Path) -> list[Result]:
    problems = check_inputs(out)
    if problems:
        return problems
    extract = out / "extract"

    def simple(name: str) -> dict:
        return json.loads((extract / f"{name}.simple.json").read_text(encoding="utf-8"))

    def docling(name: str) -> str:
        return json.loads((extract / f"{name}.docling.json").read_text(encoding="utf-8"))["document"]["md_content"]

    def simple_text(name: str) -> str:
        return "\n\n".join(simple(name)["pages"])

    ueber_uns = ueber_uns_path.read_text(encoding="utf-8").strip()
    handbook, handbook_old, new, old, it, it_old = PDFS
    workbook = out / WORKBOOK

    results = check_handbook(simple(handbook)["pages"])
    results += check_handbook_versions(simple(handbook)["pages"], simple(handbook_old)["pages"])
    results += check_travel_simple(simple_text(new))
    results += check_travel_docling(docling(new))
    results += check_travel_old(docling(old))
    results += check_legacy(simple_text(it), simple(it)["producer"])
    results += check_legacy_docling(docling(it))
    results += check_legacy_clean(simple_text(it_old))
    for name in (handbook, new, old):
        results += check_no_hyphen_artefacts(name, simple_text(name))
        results += check_ueber_uns(name, simple_text(name), ueber_uns)
    results += check_ueber_uns(it, fix_format(simple_text(it)), ueber_uns)
    results += check_ueber_uns(it_old, simple_text(it_old), ueber_uns)
    results += check_workbook(workbook)

    cells = " ".join(str(v) for row in load_workbook(workbook).worksheets[0].iter_rows(values_only=True) for v in row if v)
    texts = {handbook: docling(handbook), new: docling(new), old: docling(old),
             it: fix_format(simple_text(it)), workbook.name: cells}
    results += check_golden(yaml.safe_load(golden.read_text(encoding="utf-8")), texts, docling(handbook))
    return results


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__)
        return 2
    results = run(Path(argv[1]), Path(argv[2]), Path(argv[3]))
    for r in results:
        print(f"{'PASS' if r.ok else 'FAIL'}  {r.name}" + (f"\n      {r.detail}" if r.detail and not r.ok else ""))
    failed = sum(not r.ok for r in results)
    print(f"\n{failed} failed, {len(results) - failed} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
