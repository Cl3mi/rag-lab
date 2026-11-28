import json

from verify import (
    DISCLAIMER, HANDBOOK_HEADER, check_golden, check_handbook, check_handbook_versions, check_legacy,
    check_legacy_clean, check_legacy_docling,
    check_no_hyphen_artefacts, check_travel_docling, check_travel_old,
    check_travel_simple, check_ueber_uns, has_split, md_table_rows, run, squash,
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


def test_handbook_versions_values():
    cur = ["... bis zu 3 Tage pro Woche ... bis 9:00 Uhr bei Ihrer Teamleitung ..."]
    old = ["... bis zu 2 Tage pro Woche ... bis 8:00 Uhr bei Ihrer Personalabteilung ... Weiterbildungsbudget beträgt 1.500 € pro Person ..."
           " ... maximal 2 Home-Office-Tage pro Woche ... Krankmeldung bis 8:00 Uhr bei der Personalabteilung ..."]
    results = check_handbook_versions(cur, old)
    assert all(r.ok for r in results), [r for r in results if not r.ok]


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
    old = ("| Deutschland | 35,00 € |  |\nhöchstens 120 € pro Nacht"
           "\nDas Tagesgeld für Deutschland beträgt 35,00 € pro Reisetag."
           "\nErstattungsfähige Nebenkosten sind: Parkgebühren, Gepäckaufbewahrung, Visagebühren."
           "\nÜbernachtungspauschale Schweiz: Für die Schweiz gibt es keine Übernachtungspauschale;"
           " die Hotelkosten werden gegen Beleg bis höchstens 120 € pro Nacht erstattet.")
    assert ok(check_travel_old(old))
    assert not ok(check_travel_old(old + "\nDiese Fassung ist veraltet."))
    assert not ok(check_travel_old(old + "\nWLAN im Hotel"))
    # missing the clean echoes fails even with the outdated table present
    assert not ok(check_travel_old("| Deutschland | 35,00 € |  |\nhöchstens 120 € pro Nacht"))


def test_has_split():
    assert has_split("x Pass-\nwörter y", "Passwörter")
    assert has_split("Bereitschafts-\nhotline", "Bereitschaftshotline")
    assert not has_split("Passwörter", "Passwörter")


def test_legacy():
    text = "Pass-\nwörter und das Ticket-\nportal sowie die Bereitschafts-\nhotline"
    assert ok(check_legacy(text, "WikiPro 4.2 PDF Export"))
    assert not ok(check_legacy(text, "WeasyPrint 70.0"))
    assert not ok(check_legacy("Passwörter Ticketportal Bereitschaftshotline", "WikiPro 4.2 PDF Export"))


def test_legacy_docling():
    joined = "die Pass-\nwörter und das Ticketportal sowie die Bereitschaftshotline"
    assert ok(check_legacy_docling(joined))
    assert ok(check_legacy_docling("Passwörter, Ticketportal, Bereitschaftshotline"))
    # a forced break read as a paragraph end cannot be repaired by the format fix
    assert not ok(check_legacy_docling(joined.replace("Pass-\nwörter", "Pass-\n\nwörter")))
    assert not ok(check_legacy_docling(joined.replace("Ticketportal", "Ticket-\n \nportal")))
    assert not ok(check_legacy_docling("Passwörter und das Ticketportal"))


def test_legacy_clean():
    clean = "Passwörter mit mindestens 8 Zeichen. Schreiben Sie an it-notdienst@mcit.example."
    assert ok(check_legacy_clean(clean))
    # a leftover forced split fails the clean assertion
    assert not ok(check_legacy_clean(clean.replace("Passwörter", "Pass-\nwörter")))
    # the current-guide facts must be absent from the stale twin
    assert not ok(check_legacy_clean(clean + " Bereitschaftshotline rund um die Uhr"))
    assert not ok(check_legacy_clean(clean.replace("8 Zeichen", "14 Zeichen")))
    # missing the wrong password length fails too
    assert not ok(check_legacy_clean("Passwörter und it-notdienst@mcit.example"))
    # dropping the after-hours e-mail fails only its own Result
    no_mail = check_legacy_clean(clean.replace(" Schreiben Sie an it-notdienst@mcit.example.", ""))
    assert [r.name for r in no_mail if not r.ok] == ["#4 stale IT: after-hours e-mail"]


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


def test_run_reports_missing_or_failed_extractions_instead_of_crashing(tmp_path):
    extract = tmp_path / "extract"
    extract.mkdir()
    (extract / "IT-Leitfaden_2025.pdf.docling.json").write_text(
        json.dumps({"status": "failure", "errors": ["boom"], "document": {"md_content": ""}}), encoding="utf-8")
    (extract / "Mitarbeiterhandbuch_2025.pdf.docling.json").write_text("not json", encoding="utf-8")
    results = run(tmp_path, tmp_path / "golden.yaml", tmp_path / "ueber-uns.md")
    failed = {r.name: r.detail for r in results if not r.ok}
    assert results and all(not r.ok for r in results)
    assert any("IT-Leitfaden_2025.pdf.docling.json" in n and "failure" in d for n, d in failed.items())
    assert any("Mitarbeiterhandbuch_2025.pdf.docling.json" in n for n in failed)
    assert any("Mitarbeiterhandbuch_2025.pdf.simple.json" in n and "missing" in d for n, d in failed.items())
    assert any("Projekt-Wissensdatenbank.xlsx" in n for n in failed)
