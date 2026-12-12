"""Batch mode (ADR-008): screen many resumes overnight, with progress, a checkpoint and stage times.

The checkpoint is a run record (eval/runs/*.batch.raw.jsonl, gitignored): a first line naming
the settings, then one line per finished resume, appended and flushed as each one ends. Running
the same command again skips every resume whose SHA-256 is already in the checkpoint, so a
power cut costs at most the resume in progress. A checkpoint written with other settings is
refused rather than mixed. Progress lines name the shown id only, never resume text.
"""

import hashlib
import json
import os
import statistics
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from shortlistlens.llm import LLM
from shortlistlens.pipeline.extract import PROMPT
from shortlistlens.pipeline.parse import ParseError
from shortlistlens.schemas import Requisition
from shortlistlens.screen import screen_one


class CheckpointMismatch(ValueError):
    """The checkpoint was written for another requisition, date or setting."""


def stage_medians(lines: Sequence[dict]) -> dict[str, float]:
    """Median seconds per LLM stage across resume lines."""
    by_stage: dict[str, list[float]] = {}
    for line in lines:
        for call in line.get("calls", []):
            by_stage.setdefault(call["stage"], []).append(call["seconds"])
    return {stage: round(statistics.median(s), 2) for stage, s in by_stage.items()}


def _hms(seconds: float) -> str:
    minutes = round(seconds / 60)
    return f"{minutes // 60}h{minutes % 60:02d}m"


def _append(path: Path, line: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _load(path: Path, header: dict) -> dict[str, dict]:
    """Finished lines by sha256; raises CheckpointMismatch if the header differs."""
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not lines:
        return {}
    first = lines[0]
    if first.get("type") != "checkpoint":
        raise CheckpointMismatch(f"{path.name} is not a batch checkpoint")
    for key in ("requisition", "today", "settings", "aggregate_only"):
        if first.get(key) != header[key]:
            raise CheckpointMismatch(
                f"{path.name} was written with another {key}; use a new checkpoint file"
            )
    return {line["sha256"]: line for line in lines[1:] if "sha256" in line}


def run_batch(
    paths: Sequence[Path],
    req: Requisition,
    llm: LLM,
    today: date,
    checkpoint: Path,
    *,
    aggregate_only: bool,
    settings: dict,
    extract_prompt: str = PROMPT,
    log: Callable[[str], object] = print,
) -> list[dict]:
    """Screen each file not already in the checkpoint; return all lines in file order."""
    from shortlistlens.cli import record_line, shown_id  # cli imports this module

    header = {"type": "checkpoint", "requisition": req.id, "today": str(today),
              "settings": settings, "aggregate_only": aggregate_only}  # fmt: skip
    done = _load(checkpoint, header) if checkpoint.exists() else {}
    if not checkpoint.exists() or not checkpoint.read_text(encoding="utf-8").strip():
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        checkpoint.write_text("", encoding="utf-8")
        _append(checkpoint, header)
    total = len(paths)
    todo = sum(1 for p in paths if hashlib.sha256(p.read_bytes()).hexdigest() not in done)
    if done:
        log(f"resuming: {total - todo} of {total} already in the checkpoint")
    out: list[dict] = []
    spent: list[float] = []
    for index, path in enumerate(paths, 1):
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        if sha in done:
            out.append(done[sha])
            continue
        doc_id = shown_id(path, index, sha)
        try:
            result = screen_one(raw, doc_id, req, llm, today, extract_prompt)
        except ParseError as err:
            line = {"type": "refused", "doc_id": doc_id, "sha256": sha, "reason": str(err)}
            _append(checkpoint, line)
            out.append(line)
            log(f"[{index}/{total}] {doc_id}: refused ({err})")
            continue
        line = record_line(result, aggregate_only)
        _append(checkpoint, line)
        out.append(line)
        spent.append(result.seconds)
        left = todo - len(spent)
        stages = ", ".join(f"{c.stage} {c.seconds:.1f}s" for c in result.calls)
        log(f"[{index}/{total}] {doc_id}: {result.seconds:.1f}s ({stages}); "
            f"ETA {_hms(statistics.mean(spent) * left)}")  # fmt: skip
    return out


def batch_aggregates(lines: Sequence[dict]) -> dict:
    """Counts and times for the end-of-batch summary; no resume text."""
    resumes = [x for x in lines if x.get("type") == "resume"]
    secs = [x["seconds"] for x in resumes]
    calls = [c for x in resumes for c in x["calls"]]
    return {
        "resumes": len(resumes),
        "refused": sum(x.get("type") == "refused" for x in lines),
        "seconds_total": round(sum(secs), 1),
        "seconds_per_resume_median": round(statistics.median(secs), 1) if secs else None,
        "seconds_per_resume_max": round(max(secs), 1) if secs else None,
        "stage_seconds_median": stage_medians(resumes),
        "llm_calls": len(calls),
        "retries": sum(c["attempts"] - 1 for c in calls),
        "unparsed_calls": sum(not c["valid"] for c in calls),
        "incomplete": sum(not x["complete"] for x in resumes),
    }
