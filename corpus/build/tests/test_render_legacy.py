import re

from pypdf import PdfReader

from legacy_layout import layout_paragraph
from render_legacy import BODY_W, PRODUCER, measure, render_legacy_pdf

SOURCE = """# Titel

## Abschnitt

""" + " ".join(["Wort"] * 900) + " Pass~wörter " + " ".join(["Satz"] * 900)


def test_renders_pages_with_running_head_page_numbers_and_producer(tmp_path):
    out = render_legacy_pdf(SOURCE, tmp_path / "x.pdf", running_head="Kopfzeile Export", title="Titel")
    reader = PdfReader(out)
    assert len(reader.pages) >= 2
    texts = [p.extract_text() for p in reader.pages]
    assert all("Kopfzeile Export" in t for t in texts)
    assert "- 1 -" in texts[0] and "- 2 -" in texts[1]
    assert reader.metadata.producer == PRODUCER == "WikiPro 4.2 PDF Export"
    assert reader.metadata.title == "Titel"


def test_forced_split_is_visible_in_extracted_text(tmp_path):
    def lands(n: int) -> bool:
        para = " ".join(["Wort"] * n) + " Pass~wörter Satz"
        return any(line.endswith("Pass-") for line, _ in layout_paragraph(para, BODY_W, measure, lambda w: []))

    n = next(n for n in range(1, 200) if lands(n))
    source = "# T\n\n" + " ".join(["Wort"] * n) + " Pass~wörter Satz"
    out = render_legacy_pdf(source, tmp_path / "x.pdf", running_head="K", title="T")
    text = "\n".join(p.extract_text() for p in PdfReader(out).pages)
    assert "Pass-\nwörter" in text


def test_hyphenate_flag_toggles_syllable_splits(tmp_path):
    long_word = "Mehrfaktorauthentifizierung"

    def render(n: int, hyphenate: bool) -> str:
        source = "# T\n\n" + " ".join(["Wort"] * n) + f" {long_word} " + " ".join(["Satz"] * 5)
        out = render_legacy_pdf(source, tmp_path / f"{hyphenate}-{n}.pdf",
                                running_head="K", title="T", hyphenate=hyphenate)
        return "\n".join(p.extract_text() for p in PdfReader(out).pages)

    # A letter immediately before "-\n" marks a syllable split (the page footer "- N -" has a space
    # before its dash, and the filler words carry no "~" and no "-").
    split = re.compile(r"\w-\n")
    n = next(n for n in range(1, 200) if split.search(render(n, True)))
    assert split.search(render(n, True))
    assert not split.search(render(n, False))


def test_output_is_deterministic(tmp_path):
    a = render_legacy_pdf(SOURCE, tmp_path / "a.pdf", running_head="K", title="T").read_bytes()
    b = render_legacy_pdf(SOURCE, tmp_path / "b.pdf", running_head="K", title="T").read_bytes()
    assert a == b


def test_word_spacing_is_reset_for_unjustified_lines(tmp_path):
    out = render_legacy_pdf(SOURCE + "\n\n## Schlussüberschrift", tmp_path / "x.pdf", running_head="K", title="T")
    content = b"".join(p.get_contents().get_data() for p in PdfReader(out).pages).decode("latin-1")
    blocks = content.split("BT")
    heading = next(b for b in blocks if "Schluss" in b)
    assert "0 Tw" in heading
