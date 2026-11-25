"""Reference format fix for PDFs with hard line breaks and syllable hyphenation.

The n8n Code node (workflows/code/format-fix.js) does exactly this; keep the two in sync.
Lines that are Markdown structure (table rows, list items, headings) keep their line breaks,
so the fix is also safe on Docling output.
"""
import re

_HYPHENATED = re.compile(r"([a-zäöüß])-[ \t]*\n[ \t]*([a-zäöüß])")
_STRUCTURE = re.compile(r"^[ \t]*(\||#|[-*] |\d+\. )")


def _joinable(line: str) -> bool:
    return line.strip(" \t") != "" and not _STRUCTURE.match(line)


def fix_format(text: str) -> str:
    """Rejoin words split at a line end, then turn single line breaks inside paragraphs into spaces."""
    text = _HYPHENATED.sub(r"\1\2", text)
    lines = text.split("\n")
    out = lines[0]
    for prev, line in zip(lines, lines[1:]):
        if _joinable(prev) and _joinable(line):
            out = out.rstrip(" \t") + " " + line.lstrip(" \t")
        else:
            out += "\n" + line
    return out
