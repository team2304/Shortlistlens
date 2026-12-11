"""labels_check.py: label files follow docs/LABELLING.md §7 (ids, verdicts, spans; never text)."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("lc", ROOT / "scripts/checks/labels_check.py")
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

REQ = ROOT / "eval/requisitions/req-qa.json"
REQ_IDS = [r["id"] for k in ("must_haves", "nice_to_haves")
           for r in json.loads(REQ.read_text(encoding="utf-8"))[k]]  # fmt: skip
TEXT = "Position: QA Engineer\nExperience: 3 years (self-reported)\n\nCV\nTested web apps.\n"
PIN = "djinni-cv-en@" + lc.PINS["djinni-cv-en"].revision[:12]


def item(**kw):
    verdicts = [{"requirement_id": r, "verdict": "not_shown", "span": None,
                 "evidence_type": None} for r in REQ_IDS]  # fmt: skip
    verdicts[0] = {"requirement_id": REQ_IDS[0], "verdict": "met", "span": [22, 59],
                   "evidence_type": "years-line"}  # fmt: skip
    base = {"item_id": "abc-1", "requisition_id": "req-qa", "status": "labelled",
            "leaks": [], "verdicts": verdicts}  # fmt: skip
    return base | kw


def setup(tmp_path, items, header=None, track="real"):
    (tmp_path / "eval/requisitions").mkdir(parents=True)
    (tmp_path / "eval/requisitions/req-qa.json").write_text(REQ.read_text(encoding="utf-8"))
    if track == "real":
        text_dir = tmp_path / "data/external/djinni-cv-en/sample/dev/qa"
    else:
        text_dir = tmp_path / "eval/datasets/dev"
    text_dir.mkdir(parents=True)
    (text_dir / "abc-1.txt").write_text(TEXT, encoding="utf-8", newline="\n")
    dataset = PIN if track == "real" else "synthetic-s@5ff7af6"
    if header is None:
        header = ["# labeller: talent-head (AI)", f"# dataset: {dataset}",
                  "# session: dev 2026-12-12"]  # fmt: skip
    path = tmp_path / "eval/labels/dev" / f"{track}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(header + [json.dumps(i) for i in items]) + "\n", encoding="utf-8")
    return path


def check(tmp_path, items, **kw):
    path = setup(tmp_path, items, **kw)
    return lc.check_file(path, tmp_path)


def test_a_valid_real_file_passes(tmp_path):
    assert check(tmp_path, [item()]) == ([], [])


def test_a_valid_synthetic_file_passes(tmp_path):
    assert check(tmp_path, [item()], track="synthetic") == ([], [])


@pytest.mark.parametrize("header", [
    ["# dataset: " + PIN],
    ["# labeller: talent-head (AI)"],
    ["# labeller: someone else", "# dataset: " + PIN],
    ["# labeller: talent-head (AI)", "# dataset: djinni-cv-en@000000000000"],
])  # fmt: skip
def test_headers_are_required_and_must_match_the_pin(tmp_path, header):
    errors, _ = check(tmp_path, [item()], header=header)
    assert errors


def test_text_bearing_keys_are_refused_at_any_level(tmp_path):
    bad = item()
    bad["verdicts"][0]["quote"] = "Tested web apps."
    errors, _ = check(tmp_path, [bad, item(item_id="abc-2", note="x")])
    assert sum("key" in e for e in errors) == 2
    assert all("Tested web apps" not in e for e in errors)


def test_every_requirement_needs_exactly_one_verdict(tmp_path):
    missing = item()
    missing["verdicts"] = missing["verdicts"][1:]
    double = item(item_id="abc-2")
    double["verdicts"].append(double["verdicts"][-1])
    unknown = item(item_id="abc-3", requisition_id="req-nope")
    errors, _ = check(tmp_path, [missing, double, unknown])
    assert any("missing" in e for e in errors)
    assert any("twice" in e for e in errors)
    assert any("req-nope" in e for e in errors)


def test_span_rules(tmp_path):
    no_span = item()
    no_span["verdicts"][0]["span"] = None
    shown_span = item(item_id="abc-2")
    shown_span["verdicts"][1] = shown_span["verdicts"][1] | {"span": [0, 5]}
    out_of_text = item(item_id="abc-3")
    out_of_text["verdicts"][0]["span"] = [10, 9999]
    too_long = item(item_id="abc-4")
    too_long["verdicts"][0]["span"] = [0, 201]
    bad_type = item(item_id="abc-5")
    bad_type["verdicts"][0]["evidence_type"] = "guess"
    errors, _ = check(tmp_path, [no_span, shown_span, out_of_text, too_long, bad_type])
    assert len(errors) >= 5


def test_leaks_need_known_codes_and_spans_in_the_text(tmp_path):
    unknown = item(leaks=[{"code": "hobby", "span": [0, 4]}])
    outside = item(item_id="abc-2", leaks=[{"code": "residence", "span": [0, 999]}])
    errors, _ = check(tmp_path, [unknown, outside])
    assert len(errors) == 2


def test_skipped_items_carry_a_reason_and_no_verdicts(tmp_path):
    ok = {"item_id": "abc-1", "requisition_id": "req-qa", "status": "skipped",
          "skip_reason": "name"}  # fmt: skip
    bad = ok | {"item_id": "abc-2", "skip_reason": "boring", "verdicts": []}
    errors, _ = check(tmp_path, [ok, bad])
    assert len(errors) >= 1 and all("abc-2" in e for e in errors)


def test_duplicate_items_fail(tmp_path):
    errors, _ = check(tmp_path, [item(), item()])
    assert any("twice" in e for e in errors)


def test_missing_text_only_warns(tmp_path):
    errors, warnings = check(tmp_path, [item(item_id="not-rendered")])
    assert errors == [] and any("not checked" in w for w in warnings)


def test_default_run_never_reads_test_labels(tmp_path):
    setup(tmp_path, [item()])
    test_file = tmp_path / "eval/labels/test/real.jsonl"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("not json\n", encoding="utf-8")
    assert lc.main(["--root", str(tmp_path)]) == 0
    assert lc.main(["--root", str(tmp_path), "--split", "test"]) == 1


def test_the_repo_passes():
    assert lc.main([]) == 0
