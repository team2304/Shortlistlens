"""Batch mode (Phase 1 task 9, ADR-008): progress, a checkpoint to resume from, per-stage time."""

import json
from datetime import date
from pathlib import Path

import pytest
from shortlistlens.batch import CheckpointMismatch, run_batch, stage_medians
from shortlistlens.llm import LLM
from shortlistlens.schemas import Requisition

from pipeline.test_screen import CannedTransport

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "data/synthetic/demo"
REQ = Requisition.model_validate_json((DEMO / "req-python-backend-mid.json").read_text())
FILES = sorted(DEMO.glob("demo-0[1-3]-*.txt"))
SETTINGS = {"model": "m:test", "extract_prompt": "extract_v2"}


class Stops(CannedTransport):
    """Fails on the n-th call, like a power cut in the middle of a batch."""

    def __init__(self, fail_at: int):
        super().__init__()
        self.calls, self.fail_at = 0, fail_at

    def chat(self, body):
        self.calls += 1
        if self.calls == self.fail_at:
            raise KeyboardInterrupt
        return super().chat(body)


def run(transport, checkpoint, settings=SETTINGS, out=None):
    llm = LLM(model="m:test", transport=transport)
    return run_batch(FILES, REQ, llm, date(2026, 12, 12), checkpoint, aggregate_only=True,
                     settings=settings, extract_prompt="extract_v2",
                     log=(out if out is not None else []).append)  # fmt: skip


def test_a_full_batch_writes_every_resume_and_reports_progress(tmp_path):
    cp = tmp_path / "b.batch.raw.jsonl"
    log: list[str] = []
    lines = run(CannedTransport(), cp, out=log)
    assert len(lines) == 3 and all(line["type"] == "resume" for line in lines)
    assert [x.split("]")[0] for x in log if x.startswith("[")] == ["[1/3", "[2/3", "[3/3"]
    assert all("ETA" in x and "extract" in x for x in log if x.startswith("["))
    saved = [json.loads(x) for x in cp.read_text(encoding="utf-8").splitlines()]
    assert saved[0]["type"] == "checkpoint" and len(saved) == 4


def test_an_interrupted_batch_resumes_without_redoing_finished_resumes(tmp_path):
    cp = tmp_path / "b.batch.raw.jsonl"
    with pytest.raises(KeyboardInterrupt):
        run(Stops(fail_at=4), cp)  # 2 calls per resume: dies inside resume 2
    assert len(cp.read_text(encoding="utf-8").splitlines()) == 2  # checkpoint + resume 1
    again = CannedTransport()
    calls = []
    again.chat = lambda body, inner=again.chat: (calls.append(1), inner(body))[1]
    lines = run(again, cp)
    assert len(lines) == 3 and len(calls) == 4  # only resumes 2 and 3 are screened
    assert len({line["sha256"] for line in lines}) == 3


def test_a_checkpoint_from_other_settings_is_refused(tmp_path):
    cp = tmp_path / "b.batch.raw.jsonl"
    run(CannedTransport(), cp)
    with pytest.raises(CheckpointMismatch):
        run(CannedTransport(), cp, settings=SETTINGS | {"model": "other"})


def test_progress_lines_carry_no_resume_text(tmp_path):
    log: list[str] = []
    run(CannedTransport(), tmp_path / "b.batch.raw.jsonl", out=log)
    body = "\n".join(p.read_text(encoding="utf-8") for p in FILES)
    for line in log:
        assert not any(w in line for w in ("FastAPI", "Django", "@example.com"))
    assert "Django" in body or "FastAPI" in body  # the check above is meaningful


def test_stage_medians():
    lines = [{"calls": [{"stage": "extract", "seconds": s}, {"stage": "match", "seconds": 2 * s}]}
             for s in (1.0, 3.0, 2.0)]  # fmt: skip
    assert stage_medians(lines) == {"extract": 2.0, "match": 4.0}


def test_the_batch_command_resumes_and_refuses_other_settings(tmp_path, monkeypatch, capsys):
    from shortlistlens import cli

    from pipeline.test_review_fixes import fake_make_llm

    monkeypatch.setattr(cli, "make_llm", fake_make_llm)
    cp = tmp_path / "b.batch.raw.jsonl"
    args = ["batch", "--req", str(DEMO / "req-python-backend-mid.json"), *map(str, FILES),
            "--checkpoint", str(cp), "--today", "2026-12-12"]  # fmt: skip
    assert cli.main(args) == 0
    assert "resumes: 3" in capsys.readouterr().out
    assert cli.main(args) == 0
    assert "3 of 3 already in the checkpoint" in capsys.readouterr().out
    assert cli.main([*args, "--model", "other:1b"]) == 2
    assert "refused" in capsys.readouterr().out


def test_extract_off_makes_one_call_and_records_counts(tmp_path):
    llm = LLM(model="m:test", transport=CannedTransport())
    off = run_batch(FILES[:1], REQ, llm, date(2026, 12, 12), tmp_path / "off.jsonl",
                    aggregate_only=True, settings=SETTINGS, extract_prompt=None,
                    log=[].append)  # fmt: skip
    assert [c["stage"] for c in off[0]["calls"]] == ["match"]
    assert off[0]["profile_status"] == "skipped" and off[0]["extract_returned"] == {}
    on = run(CannedTransport(), tmp_path / "on.jsonl")
    assert on[0]["extract_returned"] == {"experience": 0, "skills": 0, "projects": 0}
