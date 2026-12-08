"""Writes the lessons-learned knowledge base the way its Excel-loving maintainer keeps it."""
import re
import zipfile
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

WIDTHS = {"A": 22, "B": 42, "C": 62, "D": 18, "E": 10}


def render_workbook(data: dict, out_path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = data["sheet"]
    ws.append(data["columns"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DDE6F0")
    for group in data["groups"]:
        for i, row in enumerate(group["rows"]):
            ws.append([group["thema"] if i == 0 else None, row["problem"], row["loesung"].strip(), row["person"], str(row["stand"])])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for col, width in WIDTHS.items():
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    wb.properties.creator = "M. Huber"
    wb.properties.created = datetime(2024, 8, 12, 9, 0)
    wb.properties.modified = datetime(2024, 8, 12, 9, 0)
    wb.save(out_path)
    _normalize_zip(out_path)
    return out_path


def render_facts(data: dict, out_path: Path) -> Path:
    """A tiny plain workbook (header + a few facts) for the share demo."""
    wb = Workbook()
    ws = wb.active
    ws.title = data["sheet"]
    ws.append(data["columns"])
    for row in data["rows"]:
        ws.append(row)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 70
    wb.properties.creator = "M. Huber"
    wb.properties.created = datetime(2024, 8, 12, 9, 0)
    wb.properties.modified = datetime(2024, 8, 12, 9, 0)
    wb.save(out_path)
    _normalize_zip(out_path)
    return out_path


def _normalize_zip(path: Path) -> None:
    """openpyxl stamps 'modified' with now and zip entries with build time; pin both."""
    with zipfile.ZipFile(path) as zin:
        entries = [(info.filename, zin.read(info.filename)) for info in zin.infolist()]
    with zipfile.ZipFile(path, "w") as zout:
        for name, content in entries:
            if name == "docProps/core.xml":
                content = re.sub(
                    rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)", rb"\g<1>2024-08-12T09:00:00Z\g<2>", content
                )
            zout.writestr(zipfile.ZipInfo(name, date_time=(2024, 8, 12, 9, 0, 0)), content, compress_type=zipfile.ZIP_DEFLATED)
