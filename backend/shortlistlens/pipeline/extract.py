"""extract: RedactedDocument -> Profile. One LLM call; every kept item has a verified quote."""

from shortlistlens.pipeline._data import QuoteChecker, wrap
from shortlistlens.prompt_files import load_prompt
from shortlistlens.schemas import (
    ExtractOut,
    ExtractOutV2,
    Profile,
    QuoteTally,
    RedactedDocument,
)

PROMPT = "extract_v2"  # signed off by the Talent Head (ADR-009); v1 stays for old records
# version -> (output schema, sections it returns)
PROMPTS = {
    "extract_v1": (ExtractOut, ("experience", "skills", "projects", "education", "certificates")),
    "extract_v2": (ExtractOutV2, ("experience", "skills", "projects")),
}


def extract(doc: RedactedDocument, llm, prompt: str = PROMPT) -> tuple[Profile, QuoteTally]:
    if prompt not in PROMPTS:
        raise ValueError(f"unknown extract prompt {prompt!r}; known: {sorted(PROMPTS)}")
    schema, sections = PROMPTS[prompt]
    out = llm.structured(
        stage="extract",
        system=load_prompt(prompt),
        data=wrap("resume", doc.text),
        schema=schema,
    )
    if out is None:
        return Profile(doc_id=doc.doc_id, status="unparsed"), QuoteTally()
    checker = QuoteChecker(doc.text)
    kept: dict[str, list] = {}
    dropped = 0
    for section in sections:
        kept[section] = []
        for item in getattr(out, section):
            if checker.check(item.quote) is None:
                dropped += 1
            else:
                kept[section].append(item)
    returned = {section: len(getattr(out, section)) for section in sections}
    profile = Profile(
        doc_id=doc.doc_id, status="ok", dropped_quotes=dropped, returned=returned, **kept
    )
    return profile, checker.tally
