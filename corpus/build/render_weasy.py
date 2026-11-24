"""Markdown (with inline HTML tables) -> PDF in the MCIT house style."""
import os
from datetime import datetime
from html import escape
from pathlib import Path

import markdown
from weasyprint import CSS, HTML

STYLE = Path(__file__).resolve().parent.parent / "style" / "mcit.css"


def css_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\A ")


def render_pdf(md_text: str, out_path: Path, *, title: str, header: str, created: str) -> Path:
    stamp = datetime.fromisoformat(created)
    if stamp.tzinfo is None:
        raise ValueError(f"created must carry a timezone (WeasyPrint drops naive dates): {created!r}")
    body = markdown.markdown(md_text, extensions=["extra"])
    header_css = '@page { @top-center { content: "%s"; } }' % css_escape(header)
    html = (
        '<!doctype html><html lang="de"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title>"
        '<meta name="author" content="MCIT Consulting GmbH">'
        f'<meta name="dcterms.created" content="{created}">'
        f'<meta name="dcterms.modified" content="{created}">'
        f"<style>{header_css}</style></head><body>{body}</body></html>"
    )
    previous = os.environ.get("SOURCE_DATE_EPOCH")
    os.environ["SOURCE_DATE_EPOCH"] = str(int(stamp.timestamp()))
    try:
        HTML(string=html).write_pdf(out_path, stylesheets=[CSS(filename=str(STYLE))])
    finally:
        if previous is None:
            os.environ.pop("SOURCE_DATE_EPOCH", None)
        else:
            os.environ["SOURCE_DATE_EPOCH"] = previous
    return out_path
