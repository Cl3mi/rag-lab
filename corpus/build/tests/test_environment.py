def test_weasyprint_renders_a_pdf():
    from weasyprint import HTML

    pdf = HTML(string="<p>Grüß Gott</p>").write_pdf()
    assert pdf.startswith(b"%PDF")


def test_libraries_import():
    import jinja2, markdown, openpyxl, pyphen, pypdf, reportlab, yaml  # noqa: F401

    assert pyphen.Pyphen(lang="de_DE")
