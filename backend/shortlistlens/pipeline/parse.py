"""parse: uploaded bytes -> ParsedDocument. Walking skeleton: plain UTF-8 text only.

PDF and DOCX arrive in Phase 1 with the manifest check (ADR-007). Nothing is executed;
anything that isn't UTF-8 text within the size cap is refused with a reason.
"""

import hashlib
import re
import unicodedata

from shortlistlens.schemas import ParsedDocument

MAX_BYTES = 200_000  # a long resume is ~20 KB of text; this leaves ample room
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class ParseError(ValueError):
    """The input was refused; the message says why."""


def parse_text(raw: bytes, doc_id: str) -> ParsedDocument:
    if len(raw) > MAX_BYTES:
        raise ParseError(f"file too large: {len(raw)} bytes (limit {MAX_BYTES})")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise ParseError("not UTF-8 text; only plain text is supported in this version") from err
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", unicodedata.normalize("NFC", text))
    # Zero-width, bidi-override and tag characters can hide text from the recruiter and from
    # the instruction check; they carry no resume content, so they are dropped and counted.
    kept = "".join(c for c in text if unicodedata.category(c) != "Cf")
    removed = len(text) - len(kept)
    if not kept.strip():
        raise ParseError("file is empty")
    return ParsedDocument(
        doc_id=doc_id, text=kept, sha256=hashlib.sha256(raw).hexdigest(),
        format_chars_removed=removed,
    )  # fmt: skip
