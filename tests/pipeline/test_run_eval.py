"""The eval runner (plan task 10): test-split gate, both systems, a run file without text."""

import importlib.util
import json
from pathlib import Path

from shortlistlens.llm import LLM

from pipeline.test_screen import CannedTransport

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("run_eval", ROOT / "scripts/eval/run_eval.py")
run_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_eval)


def test_the_test_split_is_refused_without_a_recorded_approval(tmp_path, capsys):
    rc = run_eval.main(["--split", "test", "--system", "bm25", "--runs-dir", str(tmp_path)])
    assert rc == 2 and "hard rule 9" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


def test_an_approval_must_name_the_current_commit(tmp_path):
    sha = run_eval.git_sha(ROOT)
    (tmp_path / "eval/approvals").mkdir(parents=True)
    (tmp_path / "eval/approvals/test-0000000.md").write_text(run_eval.APPROVAL_LINE)
    try:
        run_eval.check_approval(tmp_path, "test", sha, clean=True)
        raise AssertionError("an approval for another commit was accepted")
    except run_eval.EvalRefused:
        pass
    (tmp_path / f"eval/approvals/test-{sha}.md").write_text(run_eval.APPROVAL_LINE)
    run_eval.check_approval(tmp_path, "test", sha, clean=True)


def test_bm25_on_synthetic_dev_writes_metrics_and_items(tmp_path):
    assert run_eval.main(["--split", "dev", "--track", "synthetic", "--system", "bm25",
                          "--runs-dir", str(tmp_path)]) == 0  # fmt: skip
    record = json.loads(next(tmp_path.glob("*-dev-*-bm25.json")).read_text(encoding="utf-8"))
    syn = record["tracks"]["synthetic"]
    assert 0 <= syn["verdicts"]["accuracy"]["value"] <= 1
    lo, hi = syn["verdicts"]["accuracy"]["ci95"]
    assert lo <= syn["verdicts"]["accuracy"]["value"] <= hi
    assert syn["bm25"]["threshold"] >= 0 and len(syn["items"]) == syn["verdicts"]["items"]


def test_the_pipeline_run_resumes_and_records_counts_only(tmp_path):
    llm = LLM(model="m:test", transport=CannedTransport())
    args = ["--split", "dev", "--track", "synthetic", "--limit", "3", "--runs-dir", str(tmp_path)]
    assert run_eval.main(args, llm=llm) == 0
    record = json.loads(next(tmp_path.glob("*-pipeline-*.json")).read_text(encoding="utf-8"))
    syn = record["tracks"]["synthetic"]
    assert syn["verdicts"]["items"] == 3 and syn["cap_hits"]["resumes"] == 3
    assert '"quote":' not in json.dumps(record)  # counts and ids only, no quote fields
    assert record["settings"]["extract_prompt"] == "extract_v2"
    calls = []
    llm.transport.chat = lambda body, inner=llm.transport.chat: (calls.append(1), inner(body))[1]
    assert run_eval.main(args, llm=llm) == 0
    assert calls == []  # every resume came from the checkpoint


def test_a_dirty_tree_is_refused_for_the_test_split(tmp_path):
    sha = run_eval.git_sha(ROOT)
    (tmp_path / "eval/approvals").mkdir(parents=True)
    (tmp_path / f"eval/approvals/test-{sha}.md").write_text(run_eval.APPROVAL_LINE)
    try:
        run_eval.check_approval(tmp_path, "test", sha, clean=False)
        raise AssertionError("a dirty tree was accepted")
    except run_eval.EvalRefused as err:
        assert "clean" in str(err)
