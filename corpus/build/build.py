"""Renders the MCIT Consulting corpus: python build.py SRC_DIR OUT_DIR"""
import sys
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from render_legacy import render_legacy_pdf
from render_weasy import render_pdf
from render_workbook import render_facts, render_workbook

FILES = (
    "Mitarbeiterhandbuch_2025.pdf",
    "Mitarbeiterhandbuch_2022.pdf",
    "Reisekosten-Richtlinie_2025.pdf",
    "Reisekosten-Richtlinie_2023.pdf",
    "IT-Leitfaden_2025.pdf",
    "IT-Leitfaden_2021.pdf",
    "Projekt-Wissensdatenbank.xlsx",
    "Mitarbeiter-Fakten.xlsx",
)
HANDBOOK_HEADER = "MCIT Consulting GmbH · Mitarbeiterhandbuch · INTERN – VERTRAULICH"
TRAVEL_HEADER = "MCIT Consulting GmbH · Reisekosten-Richtlinie · INTERN – VERTRAULICH"


def build_all(src: Path, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    env = Environment(loader=FileSystemLoader(src), undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    ueber_uns = (src / "ueber-uns.md").read_text(encoding="utf-8").strip()
    built = []

    hb_versions = yaml.safe_load((src / "01-mitarbeiterhandbuch.versions.yaml").read_text(encoding="utf-8"))
    for year in ("2025", "2022"):
        v = hb_versions[year]
        md = env.get_template("01-mitarbeiterhandbuch.md.j2").render(ueber_uns=ueber_uns, v=v)
        built.append(render_pdf(md, out / v["file"], title=f"Mitarbeiterhandbuch {year}",
                                header=HANDBOOK_HEADER, created=v["created"]))

    versions = yaml.safe_load((src / "02-reisekosten.versions.yaml").read_text(encoding="utf-8"))
    for year in ("2025", "2023"):
        v = versions[year]
        md = env.get_template("02-reisekosten.md.j2").render(ueber_uns=ueber_uns, v=v)
        built.append(render_pdf(md, out / v["file"], title=f"Reisekosten-Richtlinie {year}",
                                header=TRAVEL_HEADER, created=v["created"]))

    it_versions = yaml.safe_load((src / "04-it-leitfaden.versions.yaml").read_text(encoding="utf-8"))
    for year in ("2025", "2021"):
        v = it_versions[year]
        legacy = env.get_template("04-it-leitfaden.md.j2").render(ueber_uns=ueber_uns, v=v)
        built.append(render_legacy_pdf(legacy, out / v["file"], running_head=v["running_head"],
                                       title=f"IT-Leitfaden {year}", hyphenate=v["hyphenate"]))

    data = yaml.safe_load((src / "05-wissensdatenbank.yaml").read_text(encoding="utf-8"))
    built.append(render_workbook(data, out / "Projekt-Wissensdatenbank.xlsx"))

    facts = yaml.safe_load((src / "06-mitarbeiter-fakten.yaml").read_text(encoding="utf-8"))
    built.append(render_facts(facts, out / "Mitarbeiter-Fakten.xlsx"))
    return built


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python build.py SRC_DIR OUT_DIR")
    for path in build_all(Path(sys.argv[1]), Path(sys.argv[2])):
        print(f"built {path.name}")
