"""Line breaking for the 'exported from an old system' PDF: greedy, with syllable hyphenation."""
from typing import Callable

Measure = Callable[[str], float]
Hyphenate = Callable[[str], list[tuple[str, str]]]  # longest split first

# A "~" marks a preferred split. It is honoured only where it lands naturally: the whole word does not
# fit, "prefix-" does, and that line is at least MIN_FILL_TO_JUSTIFY full. Otherwise it is ignored.
FORCED = "~"
MIN_FILL_TO_JUSTIFY = 0.75


def layout_paragraph(text: str, max_width: float, measure: Measure, hyphenate: Hyphenate) -> list[tuple[str, bool]]:
    lines: list[tuple[str, bool]] = []
    current: list[str] = []

    def width(words: list[str]) -> float:
        return measure(" ".join(words))

    def flush(justify: bool) -> None:
        nonlocal current
        if current:
            lines.append((" ".join(current), justify))
        current = []

    for word in text.split():
        if FORCED in word:
            prefix, _, rest = word.partition(FORCED)
            if not prefix or not rest or FORCED in rest:
                raise ValueError(f"malformed forced split in word {word!r}: need exactly one '~' between two non-empty parts")
            word = prefix + rest
            line = current + [prefix + "-"]
            if current and width(current + [word]) > max_width >= width(line) >= MIN_FILL_TO_JUSTIFY * max_width:
                current = line
                flush(True)
                current = [rest]
                continue
        if not current or width(current + [word]) <= max_width:
            current.append(word)
            continue
        if "-" not in word:
            for prefix, rest in hyphenate(word):
                if width(current + [prefix + "-"]) <= max_width:
                    current.append(prefix + "-")
                    flush(True)
                    current = [rest]
                    break
            else:
                flush(True)
                current = [word]
        else:
            flush(True)
            current = [word]
    flush(False)
    return lines
