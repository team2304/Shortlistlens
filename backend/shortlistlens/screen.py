"""Screen one resume end to end: parse -> redact -> extract -> match -> score.

At most 3 LLM calls per resume (ADR-007); the skeleton makes 2. The IdentityRecord from
redaction is dropped here: nothing on the scoring path reads it (hard rule 4).
"""

import time
from dataclasses import dataclass, field
from datetime import date

from shortlistlens.evidence import instruction_spans, quote_in_source
from shortlistlens.llm import CallRecord
from shortlistlens.pipeline.extract import PROMPT, extract
from shortlistlens.pipeline.match import MatchStats, match
from shortlistlens.pipeline.parse import parse_text
from shortlistlens.pipeline.redact import redact
from shortlistlens.pipeline.score import score
from shortlistlens.schemas import FitScore, Profile, QuoteTally, RequirementVerdict, Requisition

MAX_CALLS_PER_RESUME = 3


@dataclass
class ScreenResult:
    doc_id: str
    sha256: str
    redaction_counts: dict[str, int]
    profile: Profile
    extract_tally: QuoteTally
    verdicts: list[RequirementVerdict]
    match_stats: MatchStats
    fit: FitScore
    instruction_lines: int
    format_chars_removed: int
    shown_quotes_verified: tuple[int, int]  # (verified, shown) re-checked after the pipeline
    calls: list[CallRecord] = field(default_factory=list)
    seconds: float = 0.0


def screen_one(
    raw: bytes,
    doc_id: str,
    req: Requisition,
    llm,
    today: date,
    extract_prompt: str | None = PROMPT,
) -> ScreenResult:
    """extract_prompt=None switches extract off (match never reads it; ADR-008 decision 1)."""
    start = time.perf_counter()
    first_log = len(getattr(llm, "log", []))
    llm.calls = 0
    llm.max_calls = MAX_CALLS_PER_RESUME

    parsed = parse_text(raw, doc_id=doc_id)
    redacted, _identity = redact(parsed)  # identity is kept out of scoring on purpose
    if extract_prompt is None:
        profile, extract_tally = Profile(doc_id=doc_id, status="skipped"), QuoteTally()
    else:
        profile, extract_tally = extract(redacted, llm, prompt=extract_prompt)
    verdicts, match_stats = match(redacted, req, llm, today=today)
    fit = score(verdicts, req)

    shown = [v.quote for v in verdicts if v.quote is not None]
    shown += [i.quote for s in ("experience", "skills", "projects", "education", "certificates")
              for i in getattr(profile, s)]  # fmt: skip
    verified = sum(quote_in_source(q, redacted.text) for q in shown)

    return ScreenResult(
        doc_id=doc_id,
        sha256=parsed.sha256,
        redaction_counts=redacted.redaction_counts,
        profile=profile,
        extract_tally=extract_tally,
        verdicts=verdicts,
        match_stats=match_stats,
        fit=fit,
        instruction_lines=len(instruction_spans(redacted.text)),
        format_chars_removed=parsed.format_chars_removed,
        shown_quotes_verified=(verified, len(shown)),
        calls=list(getattr(llm, "log", [])[first_log:]),
        seconds=time.perf_counter() - start,
    )
