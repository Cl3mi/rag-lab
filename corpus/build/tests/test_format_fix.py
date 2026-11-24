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
