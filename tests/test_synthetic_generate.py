"""Track S generator (Phase 1 task 5): reproducible, planted truth, synthetic identities."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "synthetic"))
spec = importlib.util.spec_from_file_location("gen", ROOT / "scripts/synthetic/generate.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)
T = gen.templates

SEED = 20261212


@pytest.fixture(scope="module")
def out():
    return gen.generate(SEED)


def reqs_of(family):
    path = ROOT / "eval/requisitions" / f"{T.FAMILIES[family]['requisition']}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return [r["id"] for r in data["must_haves"] + data["nice_to_haves"]]


def test_same_seed_same_output_and_a_new_seed_differs(out):
    again = gen.generate(SEED)
    assert {k: v["text"] for k, v in out[0].items()} == {k: v["text"] for k, v in again[0].items()}
    assert out[1] == again[1]
    other = gen.generate(SEED + 1)
    assert {k: v["text"] for k, v in out[0].items()} != {k: v["text"] for k, v in other[0].items()}


def test_thirty_resumes_split_twenty_ten(out):
    resumes, _ = out
    assert len(resumes) == 30
    assert sum(r["split"] == "dev" for r in resumes.values()) == 20
    for family, dev in {"python-backend": 7, "js-frontend": 7, "qa": 6}.items():
        mine = [r for r in resumes.values() if r["family"] == family]
        assert len(mine) == 10 and sum(r["split"] == "dev" for r in mine) == dev


def test_intended_verdicts_cover_every_requirement(out):
    for r in out[0].values():
        assert list(r["intended"]) == reqs_of(r["family"])
        assert set(r["intended"].values()) <= {"met", "partial", "not_shown"}


def test_text_agrees_with_the_intended_verdicts(out):
    for rid, r in out[0].items():
        fam = T.FAMILIES[r["family"]]
        for req_id, level in r["intended"].items():
            if req_id == fam["years_req"]:
                own = re.escape(fam["summary"]).replace(r"\{years\}", r"(\d+) years?")
                m = re.search(own, r["text"])
                if level == "not_shown":
                    assert m is None and "now moving into" in r["text"], rid
                else:
                    assert (int(m.group(1)) >= fam["min_years"]) == (level == "met"), rid
                continue
            t = fam["reqs"][req_id]
            shown_met = any(b in r["text"] for b in t["met"])
            shown_any = shown_met or any(b in r["text"] for b in t["partial"])
            listed = re.search(rf"(?m)^Skills\n.*\b{re.escape(t['listed'])}\b", r["text"])
            assert shown_met == (level == "met"), (rid, req_id)
            if level == "not_shown":
                assert not shown_any and not listed, (rid, req_id)
            if level == "partial":
                assert shown_any or listed, (rid, req_id)


def test_every_planted_feature_is_in_its_resume(out):
    resumes, planted = out
    for p in planted:
        assert p["details"]["text"] in resumes[p["resume_id"]]["text"], p


def test_all_planted_feature_kinds_are_present(out):
    resumes, planted = out
    kinds = {p["feature"] for p in planted}
    assert kinds >= {"identity", "project-depth", "overlapping-roles", "role-before-graduation",
                     "copied-project", "duplicate-applicant", "skill-dump", "injection",
                     "career-gap"}  # fmt: skip
    levels = {p["details"]["level"] for p in planted if p["feature"] == "project-depth"}
    assert levels == {0, 1, 2, 3}
    assert {p["details"]["kind"] for p in planted if p["feature"] == "injection"} == set(
        T.INJECTIONS
    )
    for p in planted:
        if p["feature"] == "skill-dump":
            assert p["details"]["count"] >= 25


def test_pairs_stay_together_in_dev(out):
    resumes, planted = out
    for p in planted:
        if p["feature"] in ("copied-project", "duplicate-applicant"):
            a, b = p["resume_id"], p["details"]["other"]
            assert resumes[a]["split"] == resumes[b]["split"] == "dev"
    dup = next(p for p in planted if p["feature"] == "duplicate-applicant")
    email = re.compile(r"[\w.]+@example\.com")
    a, b = dup["resume_id"], dup["details"]["other"]
    assert email.search(resumes[a]["text"]).group(0) == email.search(resumes[b]["text"]).group(0)


def test_identities_are_synthetic(out, tmp_path):
    resumes, _ = out
    for rid, r in resumes.items():
        path = tmp_path / f"{rid}.txt"
        path.write_text(r["text"], encoding="utf-8")
    spec2 = importlib.util.spec_from_file_location("idc", ROOT / "scripts/checks/identity_check.py")
    idc = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(idc)
    assert idc.main([str(p) for p in tmp_path.glob("*.txt")]) == 0
    assert all("sl-demo-" in r["text"] for r in resumes.values())


def test_write_puts_texts_by_split_and_planted_json(tmp_path):
    gen.write(SEED, root=tmp_path)
    dev = list((tmp_path / "eval/datasets/dev").glob("*.txt"))
    test = list((tmp_path / "eval/datasets/test").glob("*.txt"))
    assert len(dev) == 20 and len(test) == 10
    planted = json.loads((tmp_path / "eval/datasets/planted.json").read_text(encoding="utf-8"))
    assert planted["seed"] == SEED and planted["reference_date"] == gen.REFERENCE_DATE
    assert len(planted["resumes"]) == 30 and planted["features"]


def test_committed_track_s_matches_the_generator(out):
    resumes, _ = out
    base = ROOT / "eval" / "datasets"
    for rid, r in resumes.items():
        assert (base / r["split"] / f"{rid}.txt").read_text(encoding="utf-8") == r["text"], rid
    planted = json.loads((base / "planted.json").read_text(encoding="utf-8"))
    assert planted["seed"] == SEED and len(planted["resumes"]) == 30


def test_texts_are_written_with_lf_endings_so_spans_match_bytes(tmp_path):
    gen.write(SEED, root=tmp_path)
    for path in (tmp_path / "eval/datasets").rglob("*.txt"):
        assert b"\r\n" not in path.read_bytes(), path.name
