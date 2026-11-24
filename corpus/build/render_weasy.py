"""Markdown (with inline HTML tables) -> PDF in the MCIT house style."""
from html import escape
from pathlib import Path

import markdown
from weasyprint import CSS, HTML

STYLE = Path(__file__).resolve().parent.parent / "style" / "mcit.css"


def render_pdf(md_text: str, out_path: Path, *, title: str, header: str, created: str) -> Path:
    body = markdown.markdown(md_text, extensions=["extra"])
    header_css = '@page { @top-center { content: "%s"; } }' % header.replace('"', '\\"')
    html = (
        '<!doctype html><html lang="de"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title>"
        '<meta name="author" content="MCIT Consulting GmbH">'
        f'<meta name="dcterms.created" content="{created}">'
        f'<meta name="dcterms.modified" content="{created}">'
        f"<style>{header_css}</style></head><body>{body}</body></html>"
    )
    HTML(string=html).write_pdf(out_path, stylesheets=[CSS(filename=str(STYLE))])
    return out_path
