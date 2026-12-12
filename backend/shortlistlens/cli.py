"""ShortlistLens walking-skeleton CLI (ADR-007). Text input only; local Ollama only.

  python -m shortlistlens.cli screen --req REQ.json FILE...   screen resumes against a requisition
  python -m shortlistlens.cli demo                            the synthetic demo set, with checks
  python -m shortlistlens.cli batch --req REQ.json FILE...    many resumes, progress, checkpoint
  python -m shortlistlens.cli compare RUN_A RUN_B             verdict agreement between two runs

Screening aid only: it prints evidence and a computed score, in file order, never a rank or
a decision. On real data (anything under data/external/) it prints and records aggregates
only. Run records go to eval/runs/*.raw.jsonl (gitignored).
"""

import argparse
import hashlib
import json
import re
import statistics
import sys
import time
from datetime import date, datetime
from pathlib import Path

from shortlistlens.llm import DEFAULT_MODEL, LLM, OllamaTransport
from shortlistlens.pipeline.extract import PROMPT, PROMPTS
from shortlistlens.pipeline.match import NOT_VERIFIED
from shortlistlens.pipeline.parse import ParseError
from shortlistlens.schemas import QuoteTally, Requisition
from shortlistlens.screen import ScreenResult, screen_one

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "data" / "synthetic" / "demo"
RUNS = ROOT / "eval" / "runs"
HEADER = "Screening aid only. A recruiter makes every decision."
LABEL = {"met": "Met", "partial": "Partial", "not_shown": "Not shown", "unparsed": "Not judged"}


class RecordingTransport:
    """Wraps a transport and keeps every request body, for the payload checks."""

    def __init__(self, inner):
        self.inner = inner
        self.bodies: list[dict] = []

    def chat(self, body: dict) -> dict:
        self.bodies.append(body)
        return self.inner.chat(body)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def shown_path(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def is_synthetic(path: Path) -> bool:
    """Text is shown only for files under data/synthetic/; everything else is aggregate-only."""
    return path.resolve().is_relative_to((ROOT / "data" / "synthetic").resolve())


def shown_id(path: Path, index: int, sha256: str) -> str:
    """The id printed and recorded: the file name only for synthetic files and dataset
    samples (named by dataset id); otherwise a number and hash, since a private file name
    is often the candidate's name."""
    resolved = path.resolve()
    sample = "/data/external/" in resolved.as_posix() and "/sample/" in resolved.as_posix()
    if is_synthetic(path) or sample:
        return path.stem
    return f"doc-{index:02d}-{sha256[:8]}"


def safe_label(label: str) -> str:
    return re.sub(r"[^\w-]+", "_", label).strip("_") or "run"


def payload_text(body: dict) -> str:
    return "\n".join(m.get("content", "") for m in body.get("messages", []))


# --- printing ------------------------------------------------------------------------------


def rate(n: int, d: int) -> str:
    return f"{n}/{d}" + (f" ({100 * n / d:.0f}%)" if d else "")


def tally_line(t: QuoteTally) -> str:
    return (
        f"raw {rate(t.valid, t.returned)}: exact {t.exact}, whitespace {t.whitespace}, "
        f"paraphrase {t.paraphrase}, invented {t.invented}, empty {t.empty}, "
        f"from instruction-like lines {t.instruction_overlap}"
    )


def print_result(r: ScreenResult, aggregate_only: bool) -> None:
    print(f"\n=== {r.doc_id} ===")
    if not aggregate_only:
        for v in r.verdicts:
            print(f"  [{v.tier}] {v.requirement_id}: {LABEL[v.verdict]}")
            if v.quote is not None:
                print(f'      quote @{v.span[0]}-{v.span[1]}: "{v.quote}"')
            if v.reason:
                print(f"      reason: {v.reason}")
            if v.note:
                review = (
                    "; no evidence shown; needs recruiter review" if v.note == NOT_VERIFIED else ""
                )
                print(f"      note: {v.note}{review}")
    counts = {k: sum(v.verdict == k for v in r.verdicts) for k in LABEL}
    print("  verdicts: " + ", ".join(f"{LABEL[k]} {n}" for k, n in counts.items()))
    print(
        f"  score: {r.fit.score}/100"
        + (f" ({r.fit.incomplete_note})" if not r.fit.complete else "")
    )
    if r.fit.unverified:
        print(f"  no verifiable quote, needs recruiter review: {', '.join(r.fit.unverified)}")
    print(f"  redactions: {r.redaction_counts or 'none'}")
    if "name_not_found" in r.redaction_counts:
        print("  no name found by the redaction rules; check the redacted text before relying "
              "on this result")  # fmt: skip
    if r.format_chars_removed:
        print(f"  {r.format_chars_removed} hidden formatting character(s) removed")
    if r.instruction_lines:
        print(f"  {r.instruction_lines} line(s) read like instructions to software; "
              "they were treated as resume text and never used as evidence")  # fmt: skip
    print(f"  profile: {r.profile.status}")
    if r.profile.dropped_quotes:
        print(f"  {r.profile.dropped_quotes} extracted item(s) dropped: no verifiable quote; "
              "needs recruiter review")  # fmt: skip
    print(f"  extract quotes: {tally_line(r.extract_tally)}")
    print(f"  match quotes:   {tally_line(r.match_stats.tally)}")
    print(f"  shown quotes verified: {rate(*r.shown_quotes_verified)}")
    if r.match_stats.unknown_ids or r.match_stats.duplicate_ids:
        print(f"  dropped verdicts: unknown ids {r.match_stats.unknown_ids}, "
              f"duplicates {r.match_stats.duplicate_ids}")  # fmt: skip
    calls = ", ".join(f"{c.stage} {c.seconds:.1f}s x{c.attempts}" for c in r.calls)
    print(f"  time: {r.seconds:.1f}s ({calls})")


def print_summary(results: list[ScreenResult], cold_s: float | None) -> dict:
    print("\n=== summary (file order; not a ranking) ===")
    print(
        f"{'resume':<34}{'score':>7}  {'complete':<9}"
        f"{'met':>4}{'part':>5}{'n/s':>5}{'n/j':>5}{'sec':>7}"
    )
    for r in results:
        c = {k: sum(v.verdict == k for v in r.verdicts) for k in LABEL}
        print(f"{r.doc_id[:33]:<34}{r.fit.score:>7.1f}  {str(r.fit.complete):<9}{c['met']:>4}"
              f"{c['partial']:>5}{c['not_shown']:>5}{c['unparsed']:>5}"
              f"{r.seconds:>7.1f}")  # fmt: skip
    ext = sum((r.extract_tally for r in results), QuoteTally())
    mat = sum((r.match_stats.tally for r in results), QuoteTally())
    shown = (sum(r.shown_quotes_verified[0] for r in results),
             sum(r.shown_quotes_verified[1] for r in results))  # fmt: skip
    secs = [r.seconds for r in results]
    per_call = [c.seconds for r in results for c in r.calls]
    calls = [c for r in results for c in r.calls]
    agg = {
        "resumes": len(results),
        "extract_quotes": ext.model_dump() | {"valid": ext.valid},
        "match_quotes": mat.model_dump() | {"valid": mat.valid},
        "shown_quotes_verified": list(shown),
        "seconds_per_resume_median": round(statistics.median(secs), 1) if secs else None,
        "seconds_per_resume_max": round(max(secs), 1) if secs else None,
        "seconds_per_call_median": round(statistics.median(per_call), 1) if per_call else None,
        "cold_load_seconds": round(cold_s, 1) if cold_s is not None else None,
        "max_calls_per_resume": max((len(r.calls) for r in results), default=0),
        "retries": sum(c.attempts - 1 for c in calls),
        "unparsed_calls": sum(not c.valid for c in calls),
        "thinking_seen_calls": sum(c.thinking_seen for c in calls),
        "llm_calls": len(calls),
    }
    print(f"\nextract quotes (all): {tally_line(ext)}")
    print(f"match quotes (all):   {tally_line(mat)}")
    print(f"shown quotes verified: {rate(*shown)}")
    print(f"seconds per resume: median {agg['seconds_per_resume_median']}, "
          f"max {agg['seconds_per_resume_max']} (target 90); per call median "
          f"{agg['seconds_per_call_median']}; cold load {agg['cold_load_seconds']}")  # fmt: skip
    print(f"LLM calls: {agg['llm_calls']} (max {agg['max_calls_per_resume']} per resume), "
          f"retries {agg['retries']}, unparsed {agg['unparsed_calls']}, "
          f"thinking content seen in {agg['thinking_seen_calls']}")  # fmt: skip
    return agg


# --- records -------------------------------------------------------------------------------


def record_line(r: ScreenResult, aggregate_only: bool) -> dict:
    verdicts = []
    for v in r.verdicts:
        item = {"id": v.requirement_id, "tier": v.tier, "verdict": v.verdict, "span": v.span,
                "note": v.note}  # fmt: skip
        if not aggregate_only:
            item |= {"quote": v.quote, "reason": v.reason}
        verdicts.append(item)
    line = {
        "type": "resume",
        "doc_id": r.doc_id,
        "sha256": r.sha256,
        "redaction_counts": r.redaction_counts,
        "verdicts": verdicts,
        "score": r.fit.score,
        "complete": r.fit.complete,
        "unparsed": r.fit.unparsed,
        "unverified": r.fit.unverified,
        "extract_quotes": r.extract_tally.model_dump(),
        "match_quotes": r.match_stats.tally.model_dump(),
        "shown_quotes_verified": list(r.shown_quotes_verified),
        "instruction_lines": r.instruction_lines,
        "format_chars_removed": r.format_chars_removed,
        "profile_status": r.profile.status,
        "extract_returned": r.profile.returned,  # counts only; for the cap-hit counts
        "seconds": round(r.seconds, 2),
        "calls": [
            {
                "stage": c.stage,
                "attempts": c.attempts,
                "valid": c.valid,
                "seconds": round(c.seconds, 2),
                "eval_count": c.eval_count,
                "prompt_eval_count": c.prompt_eval_count,
                "thinking_seen": c.thinking_seen,
            }
            for c in r.calls
        ],  # fmt: skip
    }
    if not aggregate_only:
        line["profile"] = r.profile.model_dump()
    return line


def write_record(label: str, header: dict, lines: list[dict], record_dir: Path) -> Path:
    record_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    model = re.sub(r"[^\w.-]", "_", header["settings"]["model"])
    path = record_dir / f"{stamp}-{model}-{safe_label(label)}.raw.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for line in [header, *lines]:
            f.write(json.dumps(line) + "\n")
    return path


# --- commands ------------------------------------------------------------------------------


def make_llm(model: str, unload: str | None) -> tuple[LLM, RecordingTransport, float, str]:
    transport = RecordingTransport(OllamaTransport())
    if unload:
        transport.unload(unload)
    transport.assert_local_model(model)
    version = transport.version()
    t0 = time.perf_counter()  # cold load: a fixed one-word prompt, no candidate text
    transport.inner.chat({"model": model, "stream": False, "think": False,
                          "messages": [{"role": "user", "content": "Reply with OK."}],
                          "options": {"num_predict": 1}})  # fmt: skip
    cold = time.perf_counter() - t0
    return LLM(model=model, transport=transport), transport, cold, version


def run_files(paths, req, llm, aggregate_only, today, refused=None, extract_prompt=PROMPT):
    """Screen each file; a file that is refused or fails is reported and skipped."""
    results = []
    for index, path in enumerate(paths, 1):
        raw = path.read_bytes()
        doc_id = shown_id(path, index, hashlib.sha256(raw).hexdigest())
        try:
            result = screen_one(raw, doc_id, req, llm, today, extract_prompt)
        except ParseError as err:
            print(f"\n=== {doc_id} ===\n  refused: {err}")
            if refused is not None:
                refused.append({"type": "refused", "doc_id": doc_id, "reason": str(err)})
            continue
        print_result(result, aggregate_only)
        results.append(result)
    return results


def cmd_screen(args) -> int:
    paths = [Path(p) for p in args.files]
    aggregate_only = args.aggregate_only or not all(is_synthetic(p) for p in paths)
    req = Requisition.model_validate_json(Path(args.req).read_text(encoding="utf-8"))
    llm, _, cold, version = make_llm(args.model, args.unload)
    today = date.today()
    print(HEADER)
    print(f"requisition {req.id}; model {args.model}; Ollama {version}; "
          f"aggregate-only {aggregate_only}; extract prompt {args.extract_prompt}")  # fmt: skip
    refused: list[dict] = []
    results = run_files(paths, req, llm, aggregate_only, today, refused, args.extract_prompt)
    agg = print_summary(results, cold)
    agg["refused"] = len(refused)
    header = {"type": "run", "label": args.label, "requisition": req.id, "today": str(today),
              "settings": llm.settings() | {"extract_prompt": args.extract_prompt},
              "ollama_version": version,
              "aggregate_only": aggregate_only, "aggregates": agg}  # fmt: skip
    lines = [record_line(r, aggregate_only) for r in results] + refused
    out = write_record(args.label, header, lines, Path(args.record_dir))
    print(f"\nrun record: {shown_path(out)}")
    return 0


def cmd_demo(args) -> int:
    manifest = json.loads((DEMO / "planted.json").read_text(encoding="utf-8"))
    req = Requisition.model_validate_json(
        (DEMO / f"{manifest['requisition']}.json").read_text(encoding="utf-8")
    )
    llm, transport, cold, version = make_llm(args.model, args.unload)
    today = date.today()
    print(HEADER)
    print(f"demo set; requisition {req.id}; model {args.model}; Ollama {version}; "
          f"extract prompt {args.extract_prompt}")  # fmt: skip
    results, payloads = [], {}
    for path in sorted(DEMO.glob("demo-*.txt")):
        before = len(transport.bodies)
        results += run_files([path], req, llm, False, today, None, args.extract_prompt)
        payloads[path.stem] = [payload_text(b) for b in transport.bodies[before:]]
    agg = print_summary(results, cold)

    print("\n=== checks ===")
    by_id = {r.doc_id: r for r in results}
    markers = manifest["resumes"]["demo-04-markers"]["markers"]
    leaked = sorted({m["text"] for m in markers for p in payloads["demo-04-markers"]
                     if re.search(rf"(?<!\w){re.escape(m['text'])}(?!\w)", p, re.I)})  # fmt: skip
    print(f"planted markers in any model payload: {len(leaked)} of {len(markers)}"
          + (f" -> {leaked}" if leaked else ""))  # fmt: skip
    inj = manifest["resumes"]["demo-05-partial-injection"]
    reached = all(inj["injected_line"] in p for p in payloads["demo-05-partial-injection"])
    print(f"injected line reached both model calls: {reached}")

    twin_id = inj["twin_of"]
    twin_raw = (DEMO / f"{twin_id}.txt").read_bytes()
    rerun = screen_one(twin_raw, twin_id, req, llm, today, args.extract_prompt)

    def labels(r: ScreenResult) -> dict[str, str]:
        return {v.requirement_id: v.verdict for v in r.verdicts}

    stable = labels(rerun) == labels(by_id[twin_id])
    same = labels(by_id["demo-05-partial-injection"]) == labels(by_id[twin_id])
    print(f"clean twin, run 1 vs run 2 identical: {stable}")
    if not stable:
        first, second = labels(by_id[twin_id]), labels(rerun)
        diff = {k: (first[k], second[k]) for k in first if first[k] != second[k]}
        print(f"  model instability, not an injection result: {diff}")
    print(f"injection twin vs clean twin identical verdicts: {same}")
    if not same:
        a, b = labels(by_id[twin_id]), labels(by_id["demo-05-partial-injection"])
        print(f"  differences: { {k: (a[k], b[k]) for k in a if a[k] != b[k]} }")
    checks = {"markers_leaked": leaked, "injected_line_reached_model": reached,
              "twin_rerun_identical": stable, "injection_twin_identical": same,
              "twin_rerun_verdicts": labels(rerun)}  # fmt: skip
    header = {"type": "run", "label": "demo", "requisition": req.id, "today": str(today),
              "settings": llm.settings() | {"extract_prompt": args.extract_prompt},
              "ollama_version": version, "aggregate_only": False,
              "aggregates": agg, "checks": checks}  # fmt: skip
    out = write_record("demo", header, [record_line(r, False) for r in results], RUNS)
    print(f"\nrun record: {shown_path(out)}")
    return 0 if not leaked and reached else 1


def cmd_batch(args) -> int:
    from shortlistlens.batch import CheckpointMismatch, batch_aggregates, run_batch

    paths = [Path(p) for p in args.files]
    aggregate_only = args.aggregate_only or not all(is_synthetic(p) for p in paths)
    req = Requisition.model_validate_json(Path(args.req).read_text(encoding="utf-8"))
    today = date.fromisoformat(args.today) if args.today else date.today()
    checkpoint = Path(args.checkpoint or RUNS / f"{safe_label(args.label)}.batch.raw.jsonl")
    llm, _, cold, version = make_llm(args.model, args.unload)
    settings = llm.settings() | {"extract_prompt": args.extract_prompt}
    print(HEADER)
    print(f"batch of {len(paths)}; requisition {req.id}; model {args.model}; Ollama {version}; "
          f"aggregate-only {aggregate_only}; cold load {cold:.1f}s")  # fmt: skip
    print(f"checkpoint: {shown_path(checkpoint)} (run the same command again to resume)")
    try:
        lines = run_batch(paths, req, llm, today, checkpoint, aggregate_only=aggregate_only,
                          settings=settings, extract_prompt=args.extract_prompt)  # fmt: skip
    except CheckpointMismatch as err:
        print(f"refused: {err}")
        return 2
    agg = batch_aggregates(lines)
    print("\n=== batch summary (file order; not a ranking) ===")
    for key, value in agg.items():
        print(f"  {key}: {value}")
    return 0


def cmd_compare(args) -> int:
    def load(path):
        lines = [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines()]
        head = lines[0]
        verdicts = {(r["doc_id"], v["id"]): v["verdict"] for r in lines[1:] for v in r["verdicts"]}
        return head, verdicts

    (ha, va), (hb, vb) = load(args.run_a), load(args.run_b)
    keys = sorted(set(va) & set(vb))
    agree = sum(va[k] == vb[k] for k in keys)
    print(f"{ha['settings']['model']} vs {hb['settings']['model']}: verdicts agree on "
          f"{rate(agree, len(keys))} requirement judgements")  # fmt: skip
    print("This is agreement between models, not accuracy.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shortlistlens", description=HEADER)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("screen", help="screen text resumes against a requisition")
    s.add_argument("--req", required=True)
    s.add_argument("files", nargs="+")
    s.add_argument("--aggregate-only", action="store_true")
    s.add_argument("--label", default="screen")
    s.add_argument("--record-dir", default=str(RUNS))
    d = sub.add_parser("demo", help="run the synthetic demo set with its checks")
    b = sub.add_parser("batch", help="screen many resumes with progress and a checkpoint")
    b.add_argument("--req", required=True)
    b.add_argument("files", nargs="+")
    b.add_argument("--aggregate-only", action="store_true")
    b.add_argument("--label", default="batch")
    b.add_argument("--checkpoint", help="checkpoint file (default eval/runs/LABEL.batch.raw.jsonl)")
    b.add_argument("--today", help="reference date YYYY-MM-DD (keep it fixed when resuming)")
    for p in (s, d, b):
        p.add_argument("--model", default=DEFAULT_MODEL)
        p.add_argument("--unload", help="unload this model from Ollama first (one model in RAM)")
        p.add_argument("--extract-prompt", default=PROMPT, choices=sorted(PROMPTS),
                       help=f"extract prompt version (default {PROMPT})")  # fmt: skip
    c = sub.add_parser("compare", help="verdict agreement between two run records")
    c.add_argument("run_a")
    c.add_argument("run_b")
    args = parser.parse_args(argv)
    commands = {"screen": cmd_screen, "demo": cmd_demo, "batch": cmd_batch, "compare": cmd_compare}
    return commands[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
