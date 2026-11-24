from format_fix import fix_format


def test_rejoins_hyphenated_words():
    assert fix_format("Pass-\nwörter müssen") == "Passwörter müssen"


def test_keeps_real_compound_hyphens():
    assert fix_format("die ERP-\nund CRM-Systeme") == "die ERP- und CRM-Systeme"
    assert fix_format("per E-\nMail") == "per E- Mail"


def test_joins_lines_inside_a_paragraph():
    assert fix_format("erste Zeile\nzweite Zeile") == "erste Zeile zweite Zeile"


def test_keeps_paragraph_breaks():
    assert fix_format("Absatz eins.\n\nAbsatz zwei.") == "Absatz eins.\n\nAbsatz zwei."


def test_handles_spaces_around_line_breaks():
    assert fix_format("Bereitschafts- \n  hotline") == "Bereitschaftshotline"


def test_keeps_markdown_table_rows():
    md = "| Land | Tagesgeld |\n|---|---|\n| Deutschland | 40,00 € |"
    assert fix_format(md) == md


def test_keeps_list_items_and_headings():
    md = "## Passwörter\n- erstes\n- zweites\n1. Schritt\n* Stern"
    assert fix_format(md) == md


def test_joins_paragraph_after_a_heading_but_not_into_it():
    assert fix_format("## Titel\nerste Zeile\nzweite Zeile") == "## Titel\nerste Zeile zweite Zeile"


def test_blank_lines_with_spaces_stay_breaks():
    assert fix_format("eins\n  \nzwei") == "eins\n  \nzwei"
