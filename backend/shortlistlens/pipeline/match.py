"""match: RedactedDocument + Requisition -> RequirementVerdict[]. One LLM call for all.

Skeleton slice: the model reads the whole redacted resume (short texts), not retrieved
chunks; retrieval arrives with longer documents. The model sees only each requirement's
id, text, kind and min_years: never weights, tiers or the rest of the intake.
"""

import json
from dataclasses import dataclass, field
from datetime import date

from shortlistlens.pipeline._data import QuoteChecker, wrap
from shortlistlens.prompt_files import load_prompt
from shortlistlens.schemas import (
    MatchOut,
    QuoteTally,
    RedactedDocument,
    RequirementVerdict,
    Requisition,
)

PROMPT = "match_v1"
NOT_VERIFIED = "quote could not be verified"


@dataclass
class MatchStats:
    tally: QuoteTally = field(default_factory=QuoteTally)
    unknown_ids: int = 0
    duplicate_ids: int = 0
    downgraded: list[str] = field(default_factory=list)


def build_data(doc: RedactedDocument, req: Requisition, today: date) -> str:
    items = [
        {"id": r.id, "text": r.text, "kind": r.kind, "min_years": r.min_years}
        for r, _ in req.requirements()
    ]
    return "\n".join(
        [
            wrap("requirements", json.dumps(items, indent=1)),
            wrap("resume", doc.text),
            f"Today: {today.isoformat()}",
        ]
    )


def match(
    doc: RedactedDocument, req: Requisition, llm, today: date | None = None
) -> tuple[list[RequirementVerdict], MatchStats]:
    today = today or date.today()
    out = llm.structured(
        stage="match", system=load_prompt(PROMPT), data=build_data(doc, req, today), schema=MatchOut
    )
    stats = MatchStats()
    if out is None:
        return [
            RequirementVerdict(
                requirement_id=r.id,
                tier=tier,
                verdict="unparsed",
                note="model output could not be read",
            )  # fmt: skip
            for r, tier in req.requirements()
        ], stats

    known = {r.id for r, _ in req.requirements()}
    by_id = {}
    for v in out.verdicts:
        if v.requirement_id not in known:
            stats.unknown_ids += 1
        elif v.requirement_id in by_id:
            stats.duplicate_ids += 1
        else:
            by_id[v.requirement_id] = v

    checker = QuoteChecker(doc.text)
    verdicts = []
    for r, tier in req.requirements():
        base = {"requirement_id": r.id, "tier": tier}
        v = by_id.get(r.id)
        if v is None:
            verdicts.append(RequirementVerdict(**base, verdict="unparsed", note="not judged"))
            continue
        if v.verdict == "not_shown":
            verdicts.append(RequirementVerdict(**base, verdict="not_shown", reason=v.reason))
            continue
        span = checker.check(v.quote)
        if span is None:
            stats.downgraded.append(r.id)
            verdicts.append(
                RequirementVerdict(**base, verdict="not_shown", reason=v.reason, note=NOT_VERIFIED)
            )
            continue
        quote = doc.text[span[0] : span[1]]
        verdicts.append(
            RequirementVerdict(**base, verdict=v.verdict, quote=quote, span=span, reason=v.reason)
        )
    stats.tally = checker.tally
    return verdicts, stats
