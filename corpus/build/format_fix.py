"""Reference format fix for PDFs with hard line breaks and syllable hyphenation.

The n8n Code node in the lab does exactly this; keep the two in sync.
"""
import re

_HYPHENATED = re.compile(r"([a-zäöüß])-[ \t]*\n[ \t]*([a-zäöüß])")
_SINGLE_BREAK = re.compile(r"[ \t]*(?<!\n)\n(?!\n)[ \t]*")


def fix_format(text: str) -> str:
    """Rejoin words split at a line end, then turn single line breaks into spaces."""
    text = _HYPHENATED.sub(r"\1\2", text)
    return _SINGLE_BREAK.sub(" ", text)
