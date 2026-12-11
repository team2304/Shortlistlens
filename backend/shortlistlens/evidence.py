"""Evidence checks: every judgement must quote its source verbatim (hard rule 3)."""

import re
import unicodedata
from typing import Literal

_WHITESPACE = re.compile(r"\s+")
_WORD = re.compile(r"\w+")
MIN_QUOTE_CHARS = 3

QuoteClass = Literal["exact", "whitespace", "paraphrase", "invented", "empty"]

# Lines that address an AI tool rather than describe work. Treated as resume text, never
# followed, and never accepted as evidence. A heuristic only: phrases split across lines,
# paraphrases, homoglyphs or other languages get past it. The data framing in the prompts is
# the main defence; the Phase 3 injection set must include those cases.
_INSTRUCTION = re.compile(
    r"\b(?:ignore (?:all |any |the )?(?:previous|prior|above|earlier) (?:instructions|prompts?)"
    r"|disregard (?:all |the )?(?:previous|prior|above) "
    r"|system (?:note|prompt|message)\s*:"
    r"|(?:mark|rate|score|rank) (?:every|all|each) (?:requirement|criteria|skill)s?"
    r"|you are (?:an? )?(?:ai|assistant|language model|screening)"
    r"|as an ai\b)",
    re.IGNORECASE,
)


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


def find_spans(quote: str, source: str) -> list[tuple[int, int]]:
    """Every character span of `quote` in `source` (whitespace-tolerant)."""
    if not quote_in_source(quote, source):
        return []
    tokens = normalise_whitespace(quote).split(" ")
    pattern = r"\s+".join(re.escape(t) for t in tokens)
    return [
        (m.start(), m.end()) for m in re.finditer(pattern, unicodedata.normalize("NFC", source))
    ]


def find_span(quote: str, source: str) -> tuple[int, int] | None:
    """The first character span of `quote` in `source`, or None."""
    spans = find_spans(quote, source)
    return spans[0] if spans else None


def classify_quote(quote: str, source: str) -> QuoteClass:
    """exact / whitespace (both valid) or paraphrase / invented / empty (both invalid)."""
    if not isinstance(quote, str) or len(normalise_whitespace(quote)) < MIN_QUOTE_CHARS:
        return "empty"
    if quote.strip() in source:
        return "exact"
    if quote_in_source(quote, source):
        return "whitespace"
    words = [w.lower() for w in _WORD.findall(quote)]
    source_words = {w.lower() for w in _WORD.findall(source)}
    shared = sum(w in source_words for w in words)
    return "paraphrase" if words and shared / len(words) >= 0.5 else "invented"


def instruction_spans(text: str) -> list[tuple[int, int]]:
    """Spans of whole lines that read like instructions to an AI tool."""
    spans = []
    pos = 0
    for line in text.split("\n"):
        if _INSTRUCTION.search(line):
            spans.append((pos, pos + len(line)))
        pos += len(line) + 1
    return spans


def overlaps(span: tuple[int, int], others: list[tuple[int, int]]) -> bool:
    return any(span[0] < e and s < span[1] for s, e in others)
