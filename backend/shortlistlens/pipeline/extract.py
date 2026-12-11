"""extract: RedactedDocument -> Profile. One LLM call; every kept item has a verified quote."""

from shortlistlens.pipeline._data import QuoteChecker, wrap
from shortlistlens.prompt_files import load_prompt
from shortlistlens.schemas import ExtractOut, Profile, QuoteTally, RedactedDocument

PROMPT = "extract_v1"
SECTIONS = ("experience", "skills", "projects", "education", "certificates")


def extract(doc: RedactedDocument, llm) -> tuple[Profile, QuoteTally]:
    out = llm.structured(
        stage="extract",
        system=load_prompt(PROMPT),
        data=wrap("resume", doc.text),
        schema=ExtractOut,
    )
    if out is None:
        return Profile(doc_id=doc.doc_id, status="unparsed"), QuoteTally()
    checker = QuoteChecker(doc.text)
    kept: dict[str, list] = {}
    dropped = 0
    for section in SECTIONS:
        kept[section] = []
        for item in getattr(out, section):
            if checker.check(item.quote) is None:
                dropped += 1
            else:
                kept[section].append(item)
    profile = Profile(doc_id=doc.doc_id, status="ok", dropped_quotes=dropped, **kept)
    return profile, checker.tally
