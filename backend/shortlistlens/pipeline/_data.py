"""Helpers shared by the LLM stages: delimited data blocks and quote bookkeeping."""

from shortlistlens.evidence import classify_quote, find_span, instruction_spans, overlaps
from shortlistlens.schemas import QuoteTally


def wrap(tag: str, text: str) -> str:
    """Put `text` between <tag> lines; a tag inside the text cannot end the block early."""
    safe = text.replace(f"</{tag}>", f"</ {tag}>").replace(f"<{tag}>", f"< {tag}>")
    return f"<{tag}>\n{safe}\n</{tag}>"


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
        span = find_span(quote, self.source)
        if span is None:
            return None
        if overlaps(span, self.blocked):
            self.tally.instruction_overlap += 1
            return None
        return span
