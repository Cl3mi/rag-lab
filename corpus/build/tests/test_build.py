from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from build import FILES, build_all

SRC = Path(__file__).resolve().parents[2] / "src"


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    build_all(SRC, out)
    return out


def text(path):
    return " ".join(" ".join(p.extract_text() for p in PdfReader(path).pages).split())


def test_all_files_built(out):
    assert sorted(p.name for p in out.iterdir()) == sorted(FILES)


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


def test_handbook_stale_echo(out):
    stale = " ".join(text(out / "Mitarbeiterhandbuch_2022.pdf").split())
    current = " ".join(text(out / "Mitarbeiterhandbuch_2025.pdf").split())
    assert "maximal 2 Home-Office-Tage pro Woche" in stale
    assert "bis 8:00 Uhr bei der Personalabteilung" in stale
    assert "Home-Office-Tage pro Woche" not in current  # echo is stale-only
    assert "bis zu 3 Tage pro Woche" in current         # 2025 answer text unchanged


def test_binding_facts(out):
    handbook = text(out / "Mitarbeiterhandbuch_2025.pdf")
    assert "bis zu 3 Tage pro Woche" in handbook and "bis 9:00 Uhr" in handbook
    new = text(out / "Reisekosten-Richtlinie_2025.pdf")
    old = text(out / "Reisekosten-Richtlinie_2023.pdf")
    assert "40,00 €" in new and "WLAN im Hotel" in new and "150 €" in new
    assert "35,00 €" in old and "WLAN" not in old and "120 €" in old
    assert "Weiterbildungsbudget" not in handbook + new + old


def test_ueber_uns_in_every_pdf(out):
    paragraph = "".join((SRC / "ueber-uns.md").read_text(encoding="utf-8").split())
    for name in FILES:
        if name.endswith(".pdf") and not name.startswith("IT-"):
            assert paragraph in "".join(text(out / name).split()), name


def test_workbook_built(out):
    assert load_workbook(out / "Projekt-Wissensdatenbank.xlsx").sheetnames == ["Lessons Learned"]


def test_facts_workbook_is_five_rows_with_a_fact_only_the_file_knows(out):
    ws = load_workbook(out / "Mitarbeiter-Fakten.xlsx").active
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    assert rows[0] == ["Thema", "Fakt"]
    assert len(rows) == 6                       # header + exactly five facts
    assert all(r[0] and r[1] for r in rows[1:])  # no empty cells, nothing to guess around
    assert any("Bruno" in r[1] for r in rows[1:])
