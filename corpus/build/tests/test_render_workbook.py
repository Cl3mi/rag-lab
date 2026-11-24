from pathlib import Path

import yaml
from openpyxl import load_workbook

from render_workbook import render_workbook

SRC = Path(__file__).resolve().parents[2] / "src" / "05-wissensdatenbank.yaml"


def build(tmp_path):
    data = yaml.safe_load(SRC.read_text(encoding="utf-8"))
    return load_workbook(render_workbook(data, tmp_path / "w.xlsx"))


def test_one_sheet_with_header(tmp_path):
    wb = build(tmp_path)
    assert wb.sheetnames == ["Lessons Learned"]
    assert [c.value for c in wb.active[1]] == ["Thema", "Problem", "Lösung", "Ansprechperson", "Stand"]


def test_thema_only_in_first_row_of_each_group(tmp_path):
    rows = list(build(tmp_path).active.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 14
    assert [r[0] for r in rows if r[0]] == ["Datenmigration", "Change Management", "Projektkommunikation", "Testmanagement"]
    assert rows[0][0] == "Datenmigration"


def test_multiline_cells_and_key_row(tmp_path):
    ws = build(tmp_path).active
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    assert sum(1 for r in rows if "\n" in r[2]) >= 3
    key = next(r for r in rows if r[1].startswith("Doppelte Kundendaten"))
    assert key[0] is None
    assert "UID-Nummer und PLZ" in key[2]
    assert ws["C3"].alignment.wrap_text


def test_deterministic_and_dated(tmp_path):
    import time

    data = yaml.safe_load(SRC.read_text(encoding="utf-8"))
    a = render_workbook(data, tmp_path / "a.xlsx").read_bytes()
    time.sleep(1.1)
    b = render_workbook(data, tmp_path / "b.xlsx").read_bytes()
    assert a == b
    assert load_workbook(tmp_path / "a.xlsx").properties.modified.year == 2024
