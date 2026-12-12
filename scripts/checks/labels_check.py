"""Validate label files against docs/LABELLING.md §7. Prints ids and reasons, never text.

Checks:
- the `# labeller: talent-head (AI)` and `# dataset:` headers (the real pin, or synthetic-s@sha);
- known requisition and requirement ids, with exactly one verdict per requirement;
- a span if and only if the verdict is met or partial; spans inside the item text, <= 200 chars;
- evidence types, leak codes, skip reasons;
- no text-bearing keys anywhere (allowed keys only).

Usage: labels_check.py [--split dev|test] [--root DIR]
The default checks dev only. Test labels are checked only with `--split test`, in a Talent Head
labelling session (hard rule 9).
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "data"))
from registry import PINS  # noqa: E402
from shortlistlens.pipeline.parse import parse_text  # noqa: E402

MAX_SPAN = 200
VERDICTS = {"met", "partial", "not_shown"}
EVIDENCE = {"work", "project", "stated", "listed", "years-line"}
LEAK_CODES = {"gender", "age", "family", "religion", "nationality-ethnicity", "health-disability",
              "military", "appearance-photo", "residence", "institution"}  # fmt: skip
SKIP_REASONS = {"name", "contact"}
ITEM_KEYS = {"item_id", "requisition_id", "status", "leaks", "verdicts", "skip_reason"}
VERDICT_KEYS = {"requirement_id", "verdict", "span", "evidence_type", "unsure"}
LEAK_KEYS = {"code", "span"}
FAMILY_OF = {"req-python-backend": "python-backend", "req-js-frontend": "js-frontend",
             "req-qa": "qa"}  # fmt: skip
REAL_PIN = f"djinni-cv-en@{PINS['djinni-cv-en'].revision[:12]}"
SYNTHETIC = re.compile(r"^synthetic-s@[0-9a-f]{7,12}$")


def requisitions(root: Path) -> dict[str, list[str]]:
    out = {}
    for path in (root / "eval" / "requisitions").glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        out[data["id"]] = [r["id"] for r in data["must_haves"] + data["nice_to_haves"]]
    return out


def item_text(root: Path, real: bool, split: str, item: dict) -> str | None:
    if real:
        family = FAMILY_OF.get(item.get("requisition_id"), "")
        path = (
            root / "data/external/djinni-cv-en/sample" / split / family / f"{item['item_id']}.txt"
        )
    else:
        path = root / "eval" / "datasets" / split / f"{item['item_id']}.txt"
    # Spans index the parsed text (line endings normalised, NFC, format characters removed),
    # the same text the pipeline works on (LABELLING.md §7).
    return parse_text(path.read_bytes(), doc_id=item["item_id"]).text if path.is_file() else None


def span_error(span, text: str | None) -> str | None:
    if not (isinstance(span, list) and len(span) == 2 and all(isinstance(x, int) for x in span)):
        return "span must be [start, end]"
    start, end = span
    if not 0 <= start < end:
        return "span must have 0 <= start < end"
    if end - start > MAX_SPAN:
        return f"span longer than {MAX_SPAN} characters"
    if text is not None and end > len(text):
        return "span ends past the item text"
    return None


def check_item(item: dict, reqs: dict, text: str | None, where: str) -> list[str]:
    errs = []
    extra = set(item) - ITEM_KEYS
    if extra:
        errs.append(f"{where}: key(s) not allowed: {sorted(extra)}")
    status = item.get("status")
    if status == "skipped":
        if item.get("skip_reason") not in SKIP_REASONS:
            errs.append(f"{where}: skip_reason must be one of {sorted(SKIP_REASONS)}")
        if "verdicts" in item or "leaks" in item:
            errs.append(f"{where}: a skipped item carries no verdicts or leaks")
        return errs
    if status != "labelled":
        return errs + [f"{where}: status must be labelled or skipped"]
    req_id = item.get("requisition_id")
    if req_id not in reqs:
        return errs + [f"{where}: unknown requisition {req_id}"]
    seen: dict[str, int] = {}
    for v in item.get("verdicts", []):
        rid = v.get("requirement_id")
        extra = set(v) - VERDICT_KEYS
        if extra:
            errs.append(f"{where} {rid}: key(s) not allowed: {sorted(extra)}")
        seen[rid] = seen.get(rid, 0) + 1
        if rid not in reqs[req_id]:
            errs.append(f"{where}: unknown requirement {rid}")
        verdict, span, etype = v.get("verdict"), v.get("span"), v.get("evidence_type")
        if verdict not in VERDICTS:
            errs.append(f"{where} {rid}: verdict must be one of {sorted(VERDICTS)}")
            continue
        if verdict == "not_shown":
            if span is not None or etype is not None:
                errs.append(f"{where} {rid}: not_shown carries no span or evidence_type")
        else:
            problem = span_error(span, text)
            if problem:
                errs.append(f"{where} {rid}: {problem}")
            if etype not in EVIDENCE:
                errs.append(f"{where} {rid}: evidence_type must be one of {sorted(EVIDENCE)}")
        if "unsure" in v and not isinstance(v["unsure"], bool):
            errs.append(f"{where} {rid}: unsure must be true or false")
    for rid in reqs[req_id]:
        if seen.get(rid, 0) == 0:
            errs.append(f"{where}: verdict missing for {rid}")
        elif seen[rid] > 1:
            errs.append(f"{where}: {rid} judged twice")
    for leak in item.get("leaks", []):
        extra = set(leak) - LEAK_KEYS
        if extra:
            errs.append(f"{where} leak: key(s) not allowed: {sorted(extra)}")
        if leak.get("code") not in LEAK_CODES:
            errs.append(f"{where} leak: unknown code {leak.get('code')}")
        problem = span_error(leak.get("span"), text)
        if problem:
            errs.append(f"{where} leak: {problem}")
    return errs


def check_file(path: Path, root: Path) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    split = path.parent.name
    lines = path.read_text(encoding="utf-8").splitlines()
    header = [ln for ln in lines if ln.startswith("#")]
    body = [(n, ln) for n, ln in enumerate(lines, 1) if ln.strip() and not ln.startswith("#")]
    name = path.relative_to(root).as_posix()
    if "# labeller: talent-head (AI)" not in header:
        errors.append(f"{name}: header '# labeller: talent-head (AI)' missing")
    datasets = [ln.removeprefix("# dataset:").strip() for ln in header
                if ln.startswith("# dataset:")]  # fmt: skip
    if len(datasets) != 1:
        errors.append(f"{name}: exactly one '# dataset:' header needed")
        return errors, warnings
    real = datasets[0] == REAL_PIN
    if not real and not SYNTHETIC.match(datasets[0]):
        errors.append(f"{name}: dataset must be {REAL_PIN} or synthetic-s@<short sha>")
        return errors, warnings
    reqs = requisitions(root)
    ids: set[str] = set()
    for n, line in body:
        where = f"{name}:{n}"
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"{where}: not valid JSON")
            continue
        if not isinstance(item, dict) or not isinstance(item.get("item_id"), str):
            errors.append(f"{where}: each line is an object with an item_id")
            continue
        where = f"{where} {item['item_id']}"
        if item["item_id"] in ids:
            errors.append(f"{where}: item labelled twice")
        ids.add(item["item_id"])
        text = item_text(root, real, split, item)
        if text is None and item.get("status") == "labelled":
            warnings.append(f"{where}: item text not found; span bounds not checked")
        errors += check_item(item, reqs, text, where)
    return errors, warnings


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    errors, warnings = [], []
    for path in sorted((args.root / "eval" / "labels" / args.split).glob("*.jsonl")):
        e, w = check_file(path, args.root)
        errors += e
        warnings += w
    for line in warnings:
        print(f"warning: {line}")
    for line in errors:
        print(line)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
