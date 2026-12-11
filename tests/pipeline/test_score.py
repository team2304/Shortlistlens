"""score: computed in code from verdicts and weights (hand-computed cases)."""

import pytest
from shortlistlens.pipeline.match import NOT_VERIFIED
from shortlistlens.pipeline.score import score
from shortlistlens.schemas import RequirementVerdict, Requisition

REQ = Requisition.model_validate(
    {
        "id": "r",
        "title": "t",
        "level": "l",
        "must_haves": [
            {"id": "a", "text": "a", "kind": "skill", "weight": 5},
            {"id": "b", "text": "b", "kind": "skill", "weight": 4},
            {"id": "c", "text": "c", "kind": "skill", "weight": 3},
            {"id": "d", "text": "d", "kind": "skill", "weight": 3},
            {"id": "e", "text": "e", "kind": "other", "weight": 3},
        ],
        "nice_to_haves": [
            {"id": "f", "text": "f", "kind": "skill", "weight": 2},
            {"id": "g", "text": "g", "kind": "skill", "weight": 1},
            {"id": "h", "text": "h", "kind": "other", "weight": 2},
        ],
    }
)
TIERS = {r.id: t for r, t in REQ.requirements()}


def verdicts(**by_id):
    out = []
    for rid, verdict in by_id.items():
        note = None
        if verdict == "unverified":
            verdict, note = "not_shown", NOT_VERIFIED
        out.append(
            RequirementVerdict(requirement_id=rid, tier=TIERS[rid], verdict=verdict, note=note)
        )
    return out


def test_all_met_scores_100_and_is_complete():
    fit = score(verdicts(**dict.fromkeys("abcdefgh", "met")), REQ)
    assert fit.score == 100.0 and fit.complete and fit.unparsed == []


def test_all_not_shown_scores_0():
    assert score(verdicts(**dict.fromkeys("abcdefgh", "not_shown")), REQ).score == 0.0


def test_mixed_case_by_hand():
    # (5 + 4 + 0.5*3 + 3 + 0) + (0.5*2 + 0 + 2) = 16.5 of 23 -> 71.7
    fit = score(
        verdicts(
            a="met",
            b="met",
            c="partial",
            d="met",
            e="not_shown",
            f="partial",
            g="unparsed",
            h="met",
        ),
        REQ,
    )
    assert fit.score == pytest.approx(71.7)
    assert not fit.complete
    assert fit.unparsed == ["g"]
    assert fit.incomplete_note == "incomplete: 1 of 8 not judged"
    credits = {line.requirement_id: line.credit for line in fit.breakdown}
    assert credits == {"a": 1, "b": 1, "c": 0.5, "d": 1, "e": 0, "f": 0.5, "g": 0, "h": 1}


def test_unverified_quote_earns_nothing_and_is_listed():
    # a unverified: (4 + 3 + 3 + 3) + (2 + 1 + 2) = 18 of 23 -> 78.3
    fit = score(verdicts(a="unverified", **dict.fromkeys("bcdefgh", "met")), REQ)
    assert fit.score == pytest.approx(78.3)
    assert fit.unverified == ["a"]
    assert fit.complete


def test_missing_verdict_counts_as_not_judged_over_the_full_denominator():
    # only a and b judged met: 9 of 23 -> 39.1; 6 not judged
    fit = score(verdicts(a="met", b="met"), REQ)
    assert fit.score == pytest.approx(39.1)
    assert fit.unparsed == ["c", "d", "e", "f", "g", "h"]
    assert fit.incomplete_note == "incomplete: 6 of 8 not judged"


def test_verdicts_for_unknown_requirements_are_ignored():
    extra = [RequirementVerdict(requirement_id="zz", tier="must_have", verdict="met")]
    fit = score(verdicts(**dict.fromkeys("abcdefgh", "not_shown")) + extra, REQ)
    assert fit.score == 0.0
    assert [line.requirement_id for line in fit.breakdown] == list("abcdefgh")
