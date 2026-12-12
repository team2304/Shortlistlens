"""quotes_to_spans.py: exact-match quotes become spans; no quote text reaches the label file."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("q2s", ROOT / "scripts/eval/quotes_to_spans.py")
q2s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q2s)

TEXT = (
    "Position: QA Engineer\nExperience: 3 years (self-reported)\n\nCV\nTested web apps in Kyiv.\n"
)
REQ = ROOT / "eval/requisitions/req-qa.json"
REQ_IDS = [r["id"] for k in ("must_haves", "nice_to_haves")
           for r in json.loads(REQ.read_text(encoding="utf-8"))[k]]  # fmt: skip


def raw(**kw):
    verdicts = [{"requirement_id": r, "verdict": "not_shown"} for r in REQ_IDS]
    verdicts[0] = {
        "requirement_id": REQ_IDS[0],
        "verdict": "met",
        "quote": "Experience: 3 years (self-reported)",
        "evidence_type": "years-line",
    }
    verdicts[1] = {
        "requirement_id": REQ_IDS[1],
        "verdict": "partial",
        "quote": "Tested web apps",
        "evidence_type": "stated",
        "unsure": True,
    }
    base = {
        "item_id": "abc-1",
        "requisition_id": "req-qa",
        "status": "labelled",
        "leaks": [{"code": "residence", "quote": "Kyiv"}],
        "verdicts": verdicts,
    }
    return base | kw  # fmt: skip


def setup(tmp_path, items):
    (tmp_path / "eval/requisitions").mkdir(parents=True)
    (tmp_path / "eval/requisitions/req-qa.json").write_text(REQ.read_text(encoding="utf-8"))
    d = tmp_path / "data/external/djinni-cv-en/sample/dev/qa"
    d.mkdir(parents=True)
    (d / "abc-1.txt").write_text(TEXT, encoding="utf-8", newline="\n")
    src = tmp_path / "raw.jsonl"
    src.write_text("\n".join(json.dumps(i) for i in items) + "\n", encoding="utf-8")
    return src


def run(tmp_path, items):
    src = setup(tmp_path, items)
    return q2s.main(["--split", "dev", "--track", "real", "--session", "dev test",
                     "--root", str(tmp_path), str(src)])  # fmt: skip


def test_quotes_become_spans_and_the_file_validates(tmp_path):
    assert run(tmp_path, [raw()]) == 0
    out = tmp_path / "eval/labels/dev/real.jsonl"
    body = out.read_text(encoding="utf-8")
    assert "Tested web apps" not in body and "Kyiv" not in body and "quote" not in body
    line = json.loads(body.splitlines()[-1])
    start, end = line["verdicts"][1]["span"]
    assert TEXT[start:end] == "Tested web apps" and line["verdicts"][1]["unsure"] is True
    assert TEXT[slice(*line["leaks"][0]["span"])] == "Kyiv"
    assert q2s.lc.check_file(out, tmp_path) == ([], [])


def test_unmatched_quotes_write_nothing_and_print_no_text(tmp_path, capsys):
    bad = raw()
    bad["verdicts"][0]["quote"] = "Experience: 30 years"
    assert run(tmp_path, [bad]) == 1
    printed = capsys.readouterr().out
    assert "no exact match" in printed and "Experience: 30" not in printed
    assert not (tmp_path / "eval/labels/dev/real.jsonl").exists()


def test_a_repeated_quote_takes_the_first_occurrence_and_is_counted(tmp_path, capsys):
    # Djinni profiles often repeat Highlights inside the CV (LABELLING.md §3).
    twice = raw()
    twice["verdicts"][1]["quote"] = "e"
    assert run(tmp_path, [twice]) == 0
    line = json.loads((tmp_path / "eval/labels/dev/real.jsonl").read_text().splitlines()[-1])
    assert line["verdicts"][1]["span"] == [TEXT.index("e"), TEXT.index("e") + 1]
    assert "1 quote(s) occur more than once" in capsys.readouterr().out


def test_skipped_items_pass_through(tmp_path):
    skipped = {"item_id": "abc-1", "requisition_id": "req-qa", "status": "skipped",
               "skip_reason": "contact"}  # fmt: skip
    assert run(tmp_path, [skipped]) == 0


def test_crlf_in_the_file_and_the_quote_maps_onto_the_parsed_text(tmp_path):
    src = setup(tmp_path, [])
    path = tmp_path / "data/external/djinni-cv-en/sample/dev/qa/abc-1.txt"
    path.write_bytes(TEXT.replace("Tested web apps", "Tested\r\nweb apps").encode("utf-8"))
    item = raw()
    item["verdicts"][1]["quote"] = "Tested\r\nweb apps"
    src.write_text(json.dumps(item) + "\n", encoding="utf-8")
    assert q2s.main(["--split", "dev", "--track", "real", "--session", "s",
                     "--root", str(tmp_path), str(src)]) == 0  # fmt: skip
    line = json.loads((tmp_path / "eval/labels/dev/real.jsonl").read_text().splitlines()[-1])
    parsed = q2s.lc.item_text(tmp_path, True, "dev", item)
    assert parsed[slice(*line["verdicts"][1]["span"])] == "Tested\nweb apps"


def test_a_repeated_leak_gets_a_span_for_every_copy(tmp_path):
    # Talent Head ruling Q10: the leak rate must catch a redactor that removes only one copy.
    src = setup(tmp_path, [])
    path = tmp_path / "data/external/djinni-cv-en/sample/dev/qa/abc-1.txt"
    path.write_text(TEXT + "Highlights\nTested web apps in Kyiv.\n", encoding="utf-8", newline="\n")
    src.write_text(json.dumps(raw()) + "\n", encoding="utf-8")
    assert q2s.main(["--split", "dev", "--track", "real", "--session", "s",
                     "--root", str(tmp_path), str(src)]) == 0  # fmt: skip
    line = json.loads((tmp_path / "eval/labels/dev/real.jsonl").read_text().splitlines()[-1])
    text = q2s.lc.item_text(tmp_path, True, "dev", raw())
    assert [x["code"] for x in line["leaks"]] == ["residence", "residence"]
    assert [text[slice(*x["span"])] for x in line["leaks"]] == ["Kyiv", "Kyiv"]
    assert line["leaks"][0]["span"] != line["leaks"][1]["span"]
