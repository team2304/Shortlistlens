"""Helpers shared by the LLM stages: delimited data blocks and quote bookkeeping."""

import re

from shortlistlens.evidence import classify_quote, find_spans, instruction_spans, overlaps
from shortlistlens.schemas import QuoteTally


def wrap(tag: str, text: str) -> str:
    """Put `text` between <tag> lines; a tag inside the text cannot end the block early."""
    safe = _DELIMITER.sub("&lt;", text)
    return f"<{tag}>\n{safe}\n</{tag}>"


# Any spelling of a tag we use as a delimiter: </RESUME>, < /resume >, <Requirements ...>
_DELIMITER = re.compile(r"<(?=\s*/?\s*(?:resume|requirements)\b)", re.IGNORECASE)


class QuoteChecker:
    """Checks model quotes against the redacted text and counts how they fared."""

    def __init__(self, source: str):
        self.source = source
        self.blocked = instruction_spans(source)
        self.tally = QuoteTally()

    def check(self, quote: str) -> tuple[int, int] | None:
        """Span of a usable quote, or None (not verbatim, or from an instruction line)."""
        self.tally.returned += 1
        kind = classify_quote(quote, self.source)
        setattr(self.tally, kind, getattr(self.tally, kind) + 1)
        spans = find_spans(quote, self.source)
        if not spans:
            return None
        clean = [s for s in spans if not overlaps(s, self.blocked)]
        if not clean:
            self.tally.instruction_overlap += 1
            return None
        return clean[0]  # the first occurrence that is not on an instruction-like line
