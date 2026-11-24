import pytest
from pypdf import PdfReader

from render_weasy import render_pdf

DISCLAIMER_START = "Dieses Dokument ist ausschließlich für den internen Gebrauch bestimmt."


def test_header_footer_and_page_numbers_on_every_page(tmp_path):
    md = "# Titel\n\n" + "\n\n".join(["Ein Absatz mit etwas Text. " * 20] * 12)
    out = render_pdf(md, tmp_path / "x.pdf", title="Titel", header="MCIT · Test · INTERN", created="2025-01-13T09:00:00+01:00")
    reader = PdfReader(out)
    assert len(reader.pages) >= 2
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text()
        assert "MCIT · Test · INTERN" in text
        assert DISCLAIMER_START in " ".join(text.split())
        assert f"Seite {i} von {len(reader.pages)}" in text
    assert reader.metadata.title == "Titel"


def test_html_tables_with_lists_render(tmp_path):
    md = "<table><tr><td>Nebenkosten</td><td><ul><li>Parkgebühren</li><li>WLAN im Hotel</li></ul></td></tr></table>"
    out = render_pdf(md, tmp_path / "t.pdf", title="T", header="H", created="2025-01-13T09:00:00+01:00")
    text = PdfReader(out).pages[0].extract_text()
    assert "Parkgebühren" in text and "WLAN im Hotel" in text


def test_creation_date_is_present(tmp_path):
    out = render_pdf("# T", tmp_path / "x.pdf", title="T", header="H", created="2025-01-13T09:00:00+01:00")
    assert PdfReader(out).metadata.creation_date.year == 2025


def test_output_is_deterministic(tmp_path):
    kw = dict(title="T", header="H", created="2025-01-13T09:00:00+01:00")
    a = render_pdf("# T\n\nText", tmp_path / "a.pdf", **kw).read_bytes()
    b = render_pdf("# T\n\nText", tmp_path / "b.pdf", **kw).read_bytes()
    assert a == b


def test_naive_created_raises(tmp_path):
    with pytest.raises(ValueError):
        render_pdf("# T", tmp_path / "x.pdf", title="T", header="H", created="2025-01-13T09:00:00")


def test_header_with_backslash_renders_literally(tmp_path):
    out = render_pdf("# T", tmp_path / "x.pdf", title="T", header=r"C:\temp", created="2025-01-13T09:00:00+01:00")
    assert r"C:\temp" in PdfReader(out).pages[0].extract_text()
