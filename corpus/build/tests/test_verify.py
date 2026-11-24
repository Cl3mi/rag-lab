from verify import (
    DISCLAIMER, HANDBOOK_HEADER, check_golden, check_handbook, check_legacy,
    check_no_hyphen_artefacts, check_travel_docling, check_travel_old,
    check_travel_simple, check_ueber_uns, has_split, md_table_rows, squash,
)

PAGE = f"{HANDBOOK_HEADER}\nText\n{DISCLAIMER[:40]}\n{DISCLAIMER[40:]}\nSeite 1 von 2"

DOCLING_2025 = """
| Kategorie   | Erstattungsfähig                                     | Nachweis |
|-------------|------------------------------------------------------|----------|
| Nebenkosten | • Parkgebühren • Gepäckaufbewahrung • WLAN im Hotel   | Beleg    |

| Land        | Tagesgeld | Nächtigungsgeld |
|-------------|-----------|-----------------|
| Deutschland | 40,00 €   |                 |
"""


def ok(results):
    return all(r.ok for r in results)


def test_squash():
    assert squash(" A b\n c ") == "abc"


def test_handbook_pass_and_fail():
    assert ok(check_handbook([PAGE, PAGE]))
    assert not ok(check_handbook([PAGE, "nur Text"]))


def test_travel_simple():
    flat = "Nebenkosten\n• Parkgebühren\nDeutschland40,00 €\nSchweiz45,00 €"
    assert ok(check_travel_simple(flat))
    assert not ok(check_travel_simple("Nebenkosten• Parkgebühren\nDeutschland40,00 €\nSchweiz45,00 €"))
    assert not ok(check_travel_simple("Nebenkosten\nDeutschland40,00 € –\nSchweiz45,00 €"))


def test_md_table_rows():
    rows = md_table_rows(DOCLING_2025)
    assert ["Deutschland", "40,00 €", ""] in rows
    assert all(not set("".join(r)) <= set("-: ") for r in rows)


def test_travel_docling():
    assert ok(check_travel_docling(DOCLING_2025))
    assert not ok(check_travel_docling(DOCLING_2025.replace("|                 |", "| 20,00 € |")))


def test_travel_old():
    old = "| Deutschland | 35,00 € |  |\nhöchstens 120 € pro Nacht"
    assert ok(check_travel_old(old))
    assert not ok(check_travel_old(old + "\nDiese Fassung ist veraltet."))
    assert not ok(check_travel_old(old + "\nWLAN im Hotel"))


def test_has_split():
    assert has_split("x Pass-\nwörter y", "Passwörter")
    assert has_split("Bereitschafts-\nhotline", "Bereitschaftshotline")
    assert not has_split("Passwörter", "Passwörter")


def test_legacy():
    text = "Pass-\nwörter und das Ticket-\nportal sowie die Bereitschafts-\nhotline"
    assert ok(check_legacy(text, "WikiPro 4.2 PDF Export"))
    assert not ok(check_legacy(text, "WeasyPrint 70.0"))
    assert not ok(check_legacy("Passwörter Ticketportal Bereitschaftshotline", "WikiPro 4.2 PDF Export"))


def test_no_hyphen_artefacts():
    assert ok(check_no_hyphen_artefacts("x.pdf", "per E-\nMail und ERP-\nund"))
    assert not ok(check_no_hyphen_artefacts("x.pdf", "Krankenstands-\ntage"))


def test_ueber_uns():
    assert ok(check_ueber_uns("x.pdf", "Vorher\nDie MCIT\nConsulting GmbH", "Die MCIT Consulting GmbH"))
    assert not ok(check_ueber_uns("x.pdf", "etwas anderes", "Die MCIT Consulting GmbH"))


def test_golden():
    entries = [
        {"id": "q01", "source_file": "a.pdf", "expected_keywords": ["3"], "answer_marker": "bis zu 3 Tage"},
        {"id": "q09", "source_file": None, "expected_keywords": [], "answer_marker": None},
    ]
    handbook = "## Weiterbildung\nindividuell vereinbart\n## Ansprechpersonen\nbis zu 3 Tage"
    assert ok(check_golden(entries, {"a.pdf": handbook}, handbook))
    assert not ok(check_golden(entries, {"a.pdf": "nichts"}, handbook))
    assert not ok(check_golden(entries, {"a.pdf": handbook + " Weiterbildungsbudget"}, handbook))
    assert not ok(check_golden(entries, {"a.pdf": handbook}, handbook.replace("individuell", "500 € pro Jahr")))
