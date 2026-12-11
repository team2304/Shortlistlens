"""The 3 Phase 1 eval requisitions (Talent Head, task 3) validate and stay free of proxies."""

import json
from pathlib import Path

import pytest
from shortlistlens.schemas import Requisition

ROOT = Path(__file__).resolve().parents[2]
REQS = sorted((ROOT / "eval" / "requisitions").glob("*.json"))
ADS = json.loads((ROOT / "eval/datasets/real/djinni-jd-en.ads.json").read_text(encoding="utf-8"))


def test_one_requisition_per_ad_family():
    assert [p.stem for p in REQS] == ["req-js-frontend", "req-python-backend", "req-qa"]
    assert {p.stem.removeprefix("req-") for p in REQS} == set(ADS["families"])


@pytest.mark.parametrize("path", REQS, ids=lambda p: p.stem)
def test_requisition_validates_and_matches_its_file_name(path):
    req = Requisition.model_validate_json(path.read_text(encoding="utf-8"))
    assert req.id == path.stem
    reqs = req.must_haves + req.nice_to_haves
    assert len({r.id for r in reqs}) == len(reqs) == 8
    assert sum(r.kind == "experience-years" for r in reqs) == 1


@pytest.mark.parametrize("path", REQS, ids=lambda p: p.stem)
def test_no_requirement_asks_for_a_protected_proxy(path):
    req = Requisition.model_validate_json(path.read_text(encoding="utf-8"))
    words = ("degree", "university", "college", "education", "english", "age", "native")
    for r in req.must_haves + req.nice_to_haves:
        assert not any(w in r.text.lower().split() for w in words), r.id
