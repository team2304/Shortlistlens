import pytest
from pydantic import ValidationError
from shortlistlens.schemas import MatchOut, Requisition


def req(**overrides):
    base = {
        "id": "req-x",
        "title": "Backend Engineer",
        "level": "mid",
        "must_haves": [{"id": "mh-a", "text": "Python", "kind": "skill", "weight": 3}],
        "nice_to_haves": [{"id": "nh-b", "text": "Docker", "kind": "skill", "weight": 1}],
    }
    return {**base, **overrides}


def test_valid_requisition_lists_requirements_with_tiers():
    r = Requisition.model_validate(req())
    assert [(x.id, tier) for x, tier in r.requirements()] == [
        ("mh-a", "must_have"),
        ("nh-b", "nice_to_have"),
    ]


def test_duplicate_requirement_ids_are_rejected():
    dup = [{"id": "mh-a", "text": "Docker", "kind": "skill", "weight": 1}]
    with pytest.raises(ValidationError, match="unique"):
        Requisition.model_validate(req(nice_to_haves=dup))


def test_requisition_needs_a_must_have():
    with pytest.raises(ValidationError):
        Requisition.model_validate(req(must_haves=[]))


@pytest.mark.parametrize("weight", [0, -2])
def test_weight_must_be_positive(weight):
    bad = [{"id": "mh-a", "text": "Python", "kind": "skill", "weight": weight}]
    with pytest.raises(ValidationError):
        Requisition.model_validate(req(must_haves=bad))


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        Requisition.model_validate(req(college_tier="top"))


def test_model_cannot_return_a_score_or_unparsed():
    with pytest.raises(ValidationError):
        MatchOut.model_validate(
            {
                "verdicts": [
                    {"requirement_id": "a", "verdict": "unparsed", "quote": "", "reason": ""}
                ]
            }
        )
    with pytest.raises(ValidationError):
        MatchOut.model_validate({"verdicts": [], "overall_fit": 90})
