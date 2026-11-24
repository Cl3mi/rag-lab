import pytest

from legacy_layout import layout_paragraph


def no_hyphenation(word):
    return []


def test_greedy_fill_and_last_line_not_justified():
    lines = layout_paragraph("aa bb cc dd", 5, len, no_hyphenation)
    assert lines == [("aa bb", True), ("cc dd", False)]


def test_forced_split_ends_the_line():
    lines = layout_paragraph("xx Pass~wörter yy", 20, len, no_hyphenation)
    assert lines[0][0] == "xx Pass-"
    assert lines[1][0].startswith("wörter")


def test_forced_split_moves_to_next_line_when_prefix_does_not_fit():
    lines = layout_paragraph("aaaa Pass~wörter", 6, len, no_hyphenation)
    assert [t for t, _ in lines] == ["aaaa", "Pass-", "wörter"]


def test_short_forced_line_is_not_justified():
    lines = layout_paragraph("Pass~wörter und mehr", 20, len, no_hyphenation)
    assert lines[0] == ("Pass-", False)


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
