"""QR codes for the lab URL: one in the terminal, one as PNG for slides."""
import io
from pathlib import Path

import qrcode


def terminal_qr(url: str) -> str:
    qr = qrcode.QRCode(border=2)
    qr.add_data(url)
    out = io.StringIO()
    qr.print_ascii(out=out, invert=True)
    return out.getvalue()


def write_png(url: str, path: Path) -> None:
    qrcode.make(url, box_size=16, border=2).save(str(path))
