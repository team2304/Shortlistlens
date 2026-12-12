"""Runtime wording check for model free text shown to the recruiter (hard rules 3 and 5).

The repo check (scripts/checks/forbidden_words.py) scans files; model output appears only at
run time, so the same list is applied here before a reason is shown. A test keeps the two
patterns identical.
"""

import re

_WORDS = r"\b(fraud\w*|fake\w*|liars?|cheat\w*|scam\w*|blacklist\w*|forged|forgery)\b"  # noqa: E501 allow-word: list
PATTERN = re.compile(_WORDS, re.I)
HIDDEN = "(model note hidden: it failed the wording check)"


def shown_reason(reason: str, has_quote: bool) -> str:
    """A reason is shown only next to a verified quote, and only if its wording passes."""
    if not has_quote or not reason:
        return ""
    return HIDDEN if PATTERN.search(reason) else reason
