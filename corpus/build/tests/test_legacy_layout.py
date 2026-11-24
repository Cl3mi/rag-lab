import pytest

from legacy_layout import layout_paragraph


def no_hyphenation(word):
    return []


def test_greedy_fill_and_last_line_not_justified():
    lines = layout_paragraph("aa bb cc dd", 5, len, no_hyphenation)
    assert lines == [("aa bb", True), ("cc dd", False)]


def test_forced_split_honoured_where_it_lands_naturally():
    # "aaaaaaaaaaaaaaa Passwörter" (26) does not fit, "aaaaaaaaaaaaaaa Pass-" (21) fills the line
    lines = layout_paragraph("aaaaaaaaaaaaaaa Pass~wörter yy", 21, len, no_hyphenation)
    assert lines == [("aaaaaaaaaaaaaaa Pass-", True), ("wörter yy", False)]


def test_forced_split_honoured_at_exactly_three_quarters_full():
    # "abcdefgh Pass-" is 14 of 18 (78 %); "abcdefgh Passwörter" (19) does not fit
    lines = layout_paragraph("abcdefgh Pass~wörter", 18, len, no_hyphenation)
    assert lines[0] == ("abcdefgh Pass-", True)


def test_forced_split_dropped_when_word_fits():
    lines = layout_paragraph("xx Pass~wörter yy", 20, len, no_hyphenation)
    assert lines == [("xx Passwörter yy", False)]


def test_forced_split_dropped_when_line_would_be_short():
    # "ab Pass-" is 8 of 12 (67 %): the ~ is ignored and the word moves on unsplit
    lines = layout_paragraph("ab Pass~wörter", 12, len, no_hyphenation)
    assert lines == [("ab", True), ("Passwörter", False)]


def test_forced_split_dropped_when_prefix_does_not_fit():
    lines = layout_paragraph("aaaa Pass~wörter", 6, len, no_hyphenation)
    assert lines == [("aaaa", True), ("Passwörter", False)]


def test_dropped_forced_split_falls_back_to_normal_hyphenation():
    seen = []

    def hyph(word):
        seen.append(word)
        return [("Passwör", "ter"), ("Pass", "wörter")] if word == "Passwörter" else []

    lines = layout_paragraph("ab Pass~wörter", 12, len, hyph)
    assert lines == [("ab Passwör-", True), ("ter", False)]
    assert seen == ["Passwörter"]


def test_forced_split_on_an_empty_line_is_never_honoured():
    # "Pass-" alone would be 5 of 6, but a line holding only the prefix is not a natural break
    lines = layout_paragraph("Pass~wörter", 6, len, no_hyphenation)
    assert lines == [("Passwörter", False)]


def test_hyphenates_long_word_at_longest_fitting_split():
    def hyph(word):
        return [("Sicher", "heits"), ("Si", "cherheits")] if word == "Sicherheits" else []

    lines = layout_paragraph("ab Sicherheits", 10, len, hyph)
    assert lines[0][0] == "ab Sicher-"
    assert lines[1][0] == "heits"


def test_never_splits_words_with_hyphen():
    def hyph(word):
        return [("Fir", "men-Laptop")]

    lines = layout_paragraph("ab Firmen-Laptop", 8, len, hyph)
    assert [t for t, _ in lines] == ["ab", "Firmen-Laptop"]


def test_overlong_word_on_empty_line_is_kept():
    lines = layout_paragraph("Donaudampfschiff", 5, len, no_hyphenation)
    assert lines == [("Donaudampfschiff", False)]


@pytest.mark.parametrize("word", ["~wörter", "Pass~", "Pa~ss~wörter", "~"])
def test_malformed_forced_split_raises_naming_the_word(word):
    with pytest.raises(ValueError, match=word):
        layout_paragraph("xx " + word, 20, len, no_hyphenation)
