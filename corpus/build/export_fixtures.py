"""Writes the extractions the n8n Code nodes are tested against (workflows/tests/fixtures/).

<pdf>.simple.txt     pages joined with a blank line, as n8n's Extract from File does
<pdf>.docling.md     Docling's Markdown
<pdf>.formatfix.txt  fix_format(<pdf>.simple.txt): the JS format fix must match it byte for byte
"""
import json
import sys
from pathlib import Path

from format_fix import fix_format


def main(extract_dir: str, fixtures_dir: str) -> None:
    src, dst = Path(extract_dir), Path(fixtures_dir)
    for simple in sorted(src.glob("*.pdf.simple.json")):
        pdf = simple.name.removesuffix(".simple.json")
        text = "\n\n".join(json.loads(simple.read_text())["pages"])
        (dst / f"{pdf}.simple.txt").write_text(text, encoding="utf-8")
        (dst / f"{pdf}.formatfix.txt").write_text(fix_format(text), encoding="utf-8")
        docling = json.loads((src / f"{pdf}.docling.json").read_text())
        (dst / f"{pdf}.docling.md").write_text(docling["document"]["md_content"], encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
