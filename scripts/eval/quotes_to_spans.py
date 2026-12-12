"""Turn the labeller's quotes into character spans (docs/LABELLING.md §3, §7).

The labeller returns verdicts with verbatim quotes. This script finds each quote in the item
text by exact match and writes span-only label files; quote text is never written to the repo.
A quote with no match is listed by id (never by text) so it can go back to the labeller, and
nothing is written while any problem remains. A quote found more than once takes its first
occurrence and is counted (Djinni profiles often repeat Highlights inside the CV). A leak
quote gets one leak entry per occurrence, so the leak rate checks every copy.

Usage:
  uv run python -I scripts/eval/quotes_to_spans.py --split dev --track real \
      --session "dev 2026-12-12" <labeller-output.jsonl>...
Input lines: {"item_id", "requisition_id", "status", "skip_reason"?,
              "leaks": [{"code", "quote"}], "verdicts": [{"requirement_id", "verdict",
              "quote", "evidence_type", "unsure"?}]}
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "labels_check", ROOT / "scripts/checks/labels_check.py"
)
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)

parse_text = lc.parse_text
SYNTHETIC_DATASET = "synthetic-s@5ff7af6"  # the commit that added track S


REPEATED = "repeated"  # not a problem: the first occurrence is used (LABELLING.md §3)


def locate(quote: str, text: str) -> tuple[list[int] | None, str | None]:
    """Span of the first exact occurrence. A repeated quote is allowed (Djinni profiles often
    repeat Highlights inside the CV) and flagged as REPEATED so it can be counted."""
    if not quote.strip():
        return None, "empty quote"
    quote = parse_text(quote.encode("utf-8"), doc_id="quote").text  # same normalisation as text
    first = text.find(quote)
    if first < 0:
        return None, "no exact match"
    repeated = text.find(quote, first + 1) >= 0
    return [first, first + len(quote)], REPEATED if repeated else None


def locate_all(quote: str, text: str) -> tuple[list[list[int]], str | None]:
    """Spans of every non-overlapping exact occurrence: a leak is checked in each copy."""
    first, why = locate(quote, text)
    if first is None:
        return [], why
    quote = parse_text(quote.encode("utf-8"), doc_id="quote").text
    spans, at = [], first[0]
    while at >= 0:
        spans.append([at, at + len(quote)])
        at = text.find(quote, at + len(quote))
    return spans, None


def convert(raw: dict, text: str | None) -> tuple[dict, list[str], int]:
    """One labeller item to a label line, problems (ids and reasons only), repeated quotes."""
    iid = raw.get("item_id", "?")
    if raw.get("status") == "skipped":
        return {k: raw[k] for k in ("item_id", "requisition_id", "status", "skip_reason")
                if k in raw}, [], 0  # fmt: skip
    if text is None:
        return {}, [f"{iid}: item text not found"], 0
    problems, verdicts, leaks, repeats = [], [], [], 0
    for v in raw.get("verdicts", []):
        rid = v.get("requirement_id")
        out = {"requirement_id": rid, "verdict": v.get("verdict"), "span": None,
               "evidence_type": None}  # fmt: skip
        if v.get("verdict") in ("met", "partial"):
            span, why = locate(v.get("quote") or "", text)
            if why == REPEATED:
                repeats += 1
            elif why:
                problems.append(f"{iid} {rid}: {why}")
            out["span"], out["evidence_type"] = span, v.get("evidence_type")
        if v.get("unsure"):
            out["unsure"] = True
        verdicts.append(out)
    for leak in raw.get("leaks", []):
        spans, why = locate_all(leak.get("quote") or "", text)
        if why:
            problems.append(f"{iid} leak {leak.get('code')}: {why}")
        leaks += [{"code": leak.get("code"), "span": span} for span in spans]
    line = {"item_id": iid, "requisition_id": raw.get("requisition_id"), "status": "labelled",
            "leaks": leaks, "verdicts": verdicts}  # fmt: skip
    return line, problems, repeats


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=["dev", "test"], required=True)
    parser.add_argument("--track", choices=["real", "synthetic"], required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--out-name", help="file name (default <track>.jsonl)")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    real = args.track == "real"
    reqs = lc.requisitions(args.root)
    lines, problems, repeats = [], [], 0
    for path in args.inputs:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            if not raw_line.strip():
                continue
            raw = json.loads(raw_line)
            text = lc.item_text(args.root, real, args.split, raw)
            line, found, rep = convert(raw, text)
            problems += found
            repeats += rep
            if line and not found:
                problems += lc.check_item(line, reqs, text, raw.get("item_id", "?"))
            lines.append(line)
    if problems:
        for p in problems:
            print(p)
        print(f"{len(problems)} problem(s); nothing written")
        return 1
    dataset = lc.REAL_PIN if real else SYNTHETIC_DATASET
    header = ["# labeller: talent-head (AI)", f"# dataset: {dataset}", f"# session: {args.session}"]
    dest = args.root / "eval" / "labels" / args.split / (args.out_name or f"{args.track}.jsonl")
    dest.parent.mkdir(parents=True, exist_ok=True)
    body = [json.dumps(line, ensure_ascii=False) for line in lines]
    dest.write_text("\n".join(header + body) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(lines)} items to {dest.relative_to(args.root).as_posix()}")
    if repeats:
        print(f"{repeats} quote(s) occur more than once; the first occurrence was used")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
