"""Evidence checks: every judgement must quote its source verbatim (hard rule 3)."""

import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")
MIN_QUOTE_CHARS = 3


def normalise_whitespace(text: str) -> str:
    """Unicode NFC, then collapse every whitespace run to one space."""
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFC", text)).strip()


def quote_in_source(quote: str, source: str) -> bool:
    """True if `quote` appears in `source`, ignoring whitespace and Unicode-form differences.

    Case, punctuation and wording must match exactly. Empty or trivially short quotes
    (under 3 characters) never count as evidence.
    """
    if not isinstance(quote, str) or not isinstance(source, str):
        return False
    needle = normalise_whitespace(quote)
    if len(needle) < MIN_QUOTE_CHARS:
        return False
    return needle in normalise_whitespace(source)
