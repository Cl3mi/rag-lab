"""Printable access cards: one per account, two columns per A4 page."""
from html import escape

import qrcode
import qrcode.image.svg

from .accounts import Account

_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>RAG Lab access cards</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 0; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8mm; padding: 10mm; }}
  .card {{ border: 1px dashed #888; padding: 6mm; display: flex; gap: 6mm; break-inside: avoid; }}
  .card svg {{ width: 32mm; height: 32mm; flex: none; }}
  h2 {{ margin: 0 0 3mm; font-size: 14pt; }}
  dl {{ margin: 0; display: grid; grid-template-columns: auto 1fr; gap: 1mm 3mm; font-size: 11pt; }}
  dt {{ color: #555; }} dd {{ margin: 0; font-family: ui-monospace, monospace; }}
</style></head><body><div class="grid">
{cards}
</div></body></html>
"""

_CARD = """<div class="card">{qr}<div><h2>RAG Lab · {name}</h2><dl>
<dt>URL</dt><dd>{url}</dd><dt>Email</dt><dd>{email}</dd><dt>Password</dt><dd>{password}</dd>
<dt>Start</dt><dd>Log in here, run "01 Index" once, then open "02 Chat"</dd>
<dt>Chunks</dt><dd>Open in browser → {url}webhook/{name}/chunks</dd>
<dt>Results</dt><dd>Open in browser → {url}webhook/{name}/results</dd>
</dl></div></div>"""


def _svg_qr(url: str) -> str:
    image = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, border=1)
    svg = image.to_string(encoding="unicode")
    return svg[svg.index("<svg"):]  # drop the XML declaration so it can be inlined


def render_handouts(url: str, accounts: list[Account]) -> str:
    qr = _svg_qr(url)
    cards = "\n".join(
        _CARD.format(qr=qr, name=escape(acc.name), url=escape(url), email=escape(acc.email), password=escape(acc.password))
        for acc in accounts
    )
    return _PAGE.format(cards=cards)
