"""score: verdicts + requisition weights -> FitScore. Code only; the model never scores.

Met earns the full weight, Partial half, Not shown and unjudged nothing. The denominator
is always the requisition's total weight, so unjudged requirements lower the score and
are listed; the score is then marked incomplete.
"""

from shortlistlens.pipeline.match import NOT_VERIFIED
from shortlistlens.schemas import FitScore, RequirementVerdict, Requisition, ScoreLine

CREDIT = {"met": 1.0, "partial": 0.5, "not_shown": 0.0, "unparsed": 0.0}


def score(verdicts: list[RequirementVerdict], req: Requisition) -> FitScore:
    by_id = {v.requirement_id: v for v in verdicts}
    lines, unparsed, unverified = [], [], []
    total = earned = 0.0
    for r, tier in req.requirements():
        v = by_id.get(r.id)
        verdict = v.verdict if v else "unparsed"
        credit = CREDIT[verdict]
        if verdict == "unparsed":
            unparsed.append(r.id)
        if v is not None and v.note == NOT_VERIFIED:
            unverified.append(r.id)
        total += r.weight
        earned += r.weight * credit
        lines.append(
            ScoreLine(
                requirement_id=r.id, tier=tier, weight=r.weight, verdict=verdict, credit=credit
            )
        )
    return FitScore(
        score=round(100 * earned / total, 1),
        complete=not unparsed,
        breakdown=lines,
        unparsed=unparsed,
        unverified=unverified,
    )
