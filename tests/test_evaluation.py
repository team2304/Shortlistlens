"""Eval metrics (docs/EVAL.md): agreement, macro-F1, bootstrap CIs, precision@5, caps, leaks."""

import json
from pathlib import Path

import pytest
from shortlistlens.evaluation import (
    accuracy,
    bootstrap_ci,
    cap_hits,
    label_score,
    leak_survival,
    macro_f1,
    precision_at_k,
    rows_for,
)
from shortlistlens.schemas import Requisition

ROOT = Path(__file__).resolve().parents[1]
REQ = Requisition.model_validate_json((ROOT / "eval/requisitions/req-qa.json").read_text())
IDS = [r.id for r, _ in REQ.requirements()]


def row(label, pred, item="a", unsure=False):
    return {"item_id": item, "label": label, "pred": pred, "unsure": unsure}


def test_accuracy_and_macro_f1():
    rows = [row("met", "met"), row("partial", "met"), row("not_shown", "not_shown"),
            row("met", "unparsed")]  # fmt: skip
    assert accuracy(rows) == 0.5
    # met: tp1 fp1 fn1 -> 0.5; partial: tp0 fn1 -> 0; not_shown: tp1 -> 1.0
    assert macro_f1(rows) == pytest.approx((0.5 + 0.0 + 1.0) / 3)


def test_a_class_with_no_labels_and_no_predictions_is_left_out_of_macro_f1():
    assert macro_f1([row("met", "met"), row("not_shown", "not_shown")]) == 1.0


def test_bootstrap_resamples_items_not_rows_and_is_seeded():
    rows = [row("met", "met", "a"), row("met", "met", "a"), row("met", "not_shown", "b")]
    lo, hi = bootstrap_ci(rows, accuracy, draws=200, seed=1)
    assert 0.0 <= lo <= hi <= 1.0 and lo < hi
    assert bootstrap_ci(rows, accuracy, draws=200, seed=1) == (lo, hi)


def test_rows_pair_labels_with_predictions():
    labels = [{"item_id": "x", "requisition_id": "req-qa", "status": "labelled", "leaks": [],
               "verdicts": [{"requirement_id": i, "verdict": "met", "span": [0, 1],
                             "evidence_type": "work"} for i in IDS]},
              {"item_id": "skip", "requisition_id": "req-qa", "status": "skipped",
               "skip_reason": "name"}]  # fmt: skip
    preds = {"x": {IDS[0]: "met", IDS[1]: "not_shown"}}
    rows = rows_for(labels, preds)
    assert len(rows) == len(IDS)
    assert rows[1] == {"item_id": "x", "requisition_id": "req-qa", "requirement_id": IDS[1],
                       "label": "met", "pred": "not_shown", "unsure": False}  # fmt: skip
    assert rows[2]["pred"] == "unparsed"  # a missing prediction counts as wrong


def test_label_score_uses_the_pipeline_credit_rule():
    verdicts = [{"requirement_id": i, "verdict": "met"} for i in IDS]
    assert label_score(verdicts, REQ) == 100.0
    assert label_score([{"requirement_id": i, "verdict": "not_shown"} for i in IDS], REQ) == 0.0


def test_precision_at_k_counts_ties_in_the_label_top_k_as_correct():
    model = {"a": 90, "b": 80, "c": 70, "d": 10}
    labels = {"a": 100, "b": 50, "c": 50, "d": 0}
    assert precision_at_k(model, labels, k=2) == 1.0  # b and c tie for the 2nd label place
    assert precision_at_k({"a": 1, "d": 2}, {"a": 9, "d": 0}, k=1) == 0.0
    assert precision_at_k({"a": 1}, {"a": 1}, k=5) == 1.0  # k shrinks to the item count


def test_cap_hits_count_resumes_at_the_extract_caps():
    lines = [{"extract_returned": {"experience": 8, "skills": 3, "projects": 5}},
             {"extract_returned": {"experience": 2, "skills": 15, "projects": 0}},
             {"extract_returned": {}}]  # fmt: skip
    assert cap_hits(lines) == {"experience": 1, "skills": 1, "projects": 1, "resumes_any": 2,
                               "resumes": 2}  # fmt: skip


def test_leak_survival_checks_every_labelled_span_in_the_redacted_text():
    parsed = "Lives in Kyiv. Studied at Some University. Kyiv again."
    redacted = "Lives in [REDACTED]. Studied at Some University. Kyiv again."
    labels = [{"item_id": "a", "status": "labelled", "leaks": [
        {"code": "residence", "span": [9, 13]},
        {"code": "institution", "span": [26, 41]},
        {"code": "residence", "span": [43, 47]}]}]  # fmt: skip
    out = leak_survival(labels, {"a": parsed}, {"a": redacted}, tagged={"a"})
    assert out["spans"] == 3 and out["spans_surviving"] == 2
    assert out["by_code"] == {"institution": [1, 1], "residence": [1, 2]}
    assert out["items_with_leaks"] == 1 and out["items_any_surviving"] == 1
    assert out["tagged"]["items_any_surviving"] == 1
    assert json.dumps(out)  # serialisable, and it holds counts only
    assert "Kyiv" not in json.dumps(out)


def test_cohen_kappa_and_self_consistency():
    from shortlistlens.evaluation import cohen_kappa, self_consistency

    assert cohen_kappa([row("met", "met"), row("not_shown", "not_shown")]) == 1.0
    assert cohen_kappa([row("met", "not_shown"), row("not_shown", "met")]) < 0
    old = [{"item_id": "a", "requisition_id": "req-qa", "status": "labelled",
            "leaks": [{"code": "age", "span": [0, 1]}],
            "verdicts": [{"requirement_id": "r1", "verdict": "met"},
                         {"requirement_id": "r2", "verdict": "partial"}]}]  # fmt: skip
    new = [{"item_id": "a", "requisition_id": "req-qa", "status": "labelled",
            "leaks": [{"code": "age", "span": [0, 1]}],
            "verdicts": [{"requirement_id": "r1", "verdict": "not_shown"},
                         {"requirement_id": "r2", "verdict": "partial"}]}]  # fmt: skip
    out = self_consistency(old, new, {"req-qa": "qa"})
    assert out["exact_agreement"] == 0.5 and out["met_not_shown_swaps"] == 1
    assert out["leak_codes_identical_items"] == 1 and out["by_family"] == {"qa": 0.5}
