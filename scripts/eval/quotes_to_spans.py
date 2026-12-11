"""Turn the labeller's quotes into character spans (docs/LABELLING.md §3, §7).

The labeller returns verdicts with verbatim quotes. This script finds each quote in the item
text by exact match and writes span-only label files; quote text is never written to the repo.
A quote with no match, or with more than one match, is listed by id (never by text) so it can go
back to the labeller. Nothing is written while any problem remains.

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

SYNTHETIC_DATASET = "synthetic-s@5ff7af6"  # the commit that added track S


def locate(quote: str, text: str) -> tuple[list[int] | None, str | None]:
    if not quote:
        return None, "empty quote"
    first = text.find(quote)
    if first < 0:
        return None, "no exact match"
    if text.find(quote, first + 1) >= 0:
        return None, "more than one match; extend the quote"
    return [first, first + len(quote)], None


def convert(raw: dict, text: str | None) -> tuple[dict, list[str]]:
    """One labeller item to a label line, plus problems (ids and reasons only)."""
    iid = raw.get("item_id", "?")
    if raw.get("status") == "skipped":
        return {k: raw[k] for k in ("item_id", "requisition_id", "status", "skip_reason")
                if k in raw}, []  # fmt: skip
    if text is None:
        return {}, [f"{iid}: item text not found"]
    problems, verdicts, leaks = [], [], []
    for v in raw.get("verdicts", []):
        rid = v.get("requirement_id")
        out = {"requirement_id": rid, "verdict": v.get("verdict"), "span": None,
               "evidence_type": None}  # fmt: skip
        if v.get("verdict") in ("met", "partial"):
            span, why = locate(v.get("quote") or "", text)
            if why:
                problems.append(f"{iid} {rid}: {why}")
            out["span"], out["evidence_type"] = span, v.get("evidence_type")
        if v.get("unsure"):
            out["unsure"] = True
        verdicts.append(out)
    for leak in raw.get("leaks", []):
        span, why = locate(leak.get("quote") or "", text)
        if why:
            problems.append(f"{iid} leak {leak.get('code')}: {why}")
        leaks.append({"code": leak.get("code"), "span": span})
    line = {"item_id": iid, "requisition_id": raw.get("requisition_id"), "status": "labelled",
            "leaks": leaks, "verdicts": verdicts}  # fmt: skip
    return line, problems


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
    lines, problems = [], []
    for path in args.inputs:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            if not raw_line.strip():
                continue
            raw = json.loads(raw_line)
            text = lc.item_text(args.root, real, args.split, raw)
            line, found = convert(raw, text)
            problems += found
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
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
