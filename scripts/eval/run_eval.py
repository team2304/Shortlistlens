"""Run the ShortlistLens evaluation on one split (the run-eval skill; docs/EVAL.md).

  uv run python -I scripts/eval/run_eval.py --split dev --track all --system pipeline \
      --model qwen3.5:9b [--no-extract] [--unload qwen3.5:4b]
  uv run python -I scripts/eval/run_eval.py --split dev --track all --system bm25

Systems: `pipeline` (the product: parse, redact, extract, match, score) runs through batch mode,
so an interrupted run resumes from its checkpoints; `bm25` is the keyword baseline with its
threshold tuned on dev labels. The test split runs only with a recorded Talent Head approval
for the current commit (eval/approvals/test-<short sha>.md, line `approved-by: talent-head`).

Writes eval/runs/<stamp>-<split>-<sha>-<label>.json: settings, metrics with 95% bootstrap
intervals, cap hits, leak counts, stage times and, on dev, per-item verdicts and scores.
It holds ids, verdicts and numbers only; quote text stays in the gitignored *.raw.jsonl.
"""

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path

from shortlistlens.baseline import run_baseline, tune_threshold
from shortlistlens.batch import batch_aggregates, run_batch, stage_medians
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
from shortlistlens.pipeline.extract import PROMPT
from shortlistlens.pipeline.match import PROMPT as MATCH_PROMPT
from shortlistlens.pipeline.parse import parse_text
from shortlistlens.pipeline.redact import redact
from shortlistlens.schemas import Requisition

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "labels_check", ROOT / "scripts/checks/labels_check.py"
)
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)

# "today" for the pipeline's year arithmetic: track S has a documented reference date; real
# profiles have none, so the end of the dataset's 2020-2023 window is used (LABELLING.md §4).
TODAY = {"synthetic": date(2026, 6, 30), "real": date(2023, 12, 31)}
APPROVAL_LINE = "approved-by: talent-head"


class EvalRefused(RuntimeError):
    """The run can't go ahead (missing approval or missing local sample)."""


def git_sha(root: Path) -> str:
    out = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=root,  # noqa: S607
                         capture_output=True, text=True, check=False)  # fmt: skip
    return out.stdout.strip() or "nogit"


def tree_is_clean(root: Path) -> bool:
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root,  # noqa: S607
                         capture_output=True, text=True, check=False)  # fmt: skip
    return out.returncode == 0 and not out.stdout.strip()


def check_approval(root: Path, split: str, sha: str, clean: bool | None = None) -> None:
    if split != "test":
        return
    if not (tree_is_clean(root) if clean is None else clean):
        raise EvalRefused("the test split runs only from a clean, committed tree; hard rule 9")
    record = root / "eval" / "approvals" / f"test-{sha}.md"
    if not record.is_file() or APPROVAL_LINE not in record.read_text(encoding="utf-8"):
        raise EvalRefused(
            f"the test split needs a recorded Talent Head approval for commit {sha} "
            f"(eval/approvals/test-{sha}.md with the line '{APPROVAL_LINE}'); hard rule 9"
        )


def load_labels(root: Path, split: str, track: str) -> list[dict]:
    path = root / "eval" / "labels" / split / f"{track}.jsonl"
    if not path.is_file():
        raise EvalRefused(f"no labels at {path.relative_to(root).as_posix()}")
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(x) for x in lines if x.strip() and not x.startswith("#")]


def item_path(root: Path, track: str, split: str, item: dict) -> Path:
    if track == "real":
        family = lc.FAMILY_OF[item["requisition_id"]]
        return (
            root / "data/external/djinni-cv-en/sample" / split / family / f"{item['item_id']}.txt"
        )
    return root / "eval" / "datasets" / split / f"{item['item_id']}.txt"


def requisition(root: Path, rid: str) -> Requisition:
    return Requisition.model_validate_json(
        (root / "eval" / "requisitions" / f"{rid}.json").read_text(encoding="utf-8")
    )


def tagged_ids(root: Path) -> set[str]:
    path = root / "eval" / "datasets" / "real" / "djinni-cv-en.sample.json"
    if not path.is_file():
        return set()
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    return {i["id"] for i in items if i.get("tagged_protected")}


def with_ci(rows: list[dict], metric) -> dict:
    lo, hi = bootstrap_ci(rows, metric)
    return {"value": round(metric(rows), 4), "ci95": [lo, hi]}


def verdict_metrics(rows: list[dict]) -> dict:
    sure = [r for r in rows if not r["unsure"]]
    confusion: dict[str, dict[str, int]] = {}
    for r in rows:
        confusion.setdefault(r["label"], {}).setdefault(r["pred"], 0)
        confusion[r["label"]][r["pred"]] += 1
    return {
        "pairs": len(rows),
        "items": len({r["item_id"] for r in rows}),
        "accuracy": with_ci(rows, accuracy),
        "macro_f1": with_ci(rows, macro_f1),
        "accuracy_without_unsure": round(accuracy(sure), 4),
        "unsure_pairs": len(rows) - len(sure),
        "confusion_label_to_pred": confusion,
        "by_requisition": {
            rid: round(accuracy([r for r in rows if r["requisition_id"] == rid]), 4)
            for rid in sorted({r["requisition_id"] for r in rows})
        },
    }


def precision_block(labelled: list[dict], model_scores: dict[str, float], reqs: dict) -> dict:
    per_req = {}
    for rid, req in reqs.items():
        items = [i for i in labelled if i["requisition_id"] == rid]
        lab = {i["item_id"]: label_score(i["verdicts"], req) for i in items}
        mod = {iid: model_scores[iid] for iid in lab if iid in model_scores}
        per_req[rid] = {"n": len(mod), "precision_at_5": round(precision_at_k(mod, lab, 5), 4)}
    values = [v["precision_at_5"] for v in per_req.values() if v["n"]]
    return {
        "mean": round(sum(values) / len(values), 4) if values else None,
        "by_requisition": per_req,
    }


def run_pipeline(root, track, split, labelled, reqs, llm, settings, extract_prompt, ckpt_dir, log):
    preds, scores, lines_all = {}, {}, []
    for rid, req in reqs.items():
        items = [i for i in labelled if i["requisition_id"] == rid]
        paths = [item_path(root, track, split, i) for i in items]
        by_sha = {hashlib.sha256(p.read_bytes()).hexdigest(): i["item_id"]
                  for p, i in zip(paths, items, strict=True)}  # fmt: skip
        log(f"--- {track} {rid}: {len(paths)} items")
        checkpoint = ckpt_dir / f"{track}-{rid}.batch.raw.jsonl"
        lines = run_batch(paths, req, llm, TODAY[track], checkpoint, aggregate_only=True,
                          settings=settings, extract_prompt=extract_prompt, log=log)  # fmt: skip
        for line in lines:
            iid = by_sha.get(line.get("sha256"))
            if iid is None or line.get("type") != "resume":
                continue
            preds[iid] = {v["id"]: v["verdict"] for v in line["verdicts"]}
            scores[iid] = line["score"]
            lines_all.append(line)
    return preds, scores, lines_all


def run_bm25(root, track, split, labelled, reqs):
    """Verdicts and rank scores; the threshold always comes from dev labels of this track."""
    dev = [i for i in load_labels(root, "dev", track) if i.get("status") == "labelled"]
    pairs = []
    for rid, req in reqs.items():
        d_items = [i for i in dev if i["requisition_id"] == rid]
        texts = {i["item_id"]: lc.item_text(root, track == "real", "dev", i) for i in d_items}
        out = run_baseline({k: v for k, v in texts.items() if v is not None}, req, 0.0)
        for i in d_items:
            if i["item_id"] in out:
                pairs += [(out[i["item_id"]]["scores"][v["requirement_id"]], v["verdict"])
                          for v in i["verdicts"]]  # fmt: skip
    threshold, dev_acc = tune_threshold(pairs)
    preds, scores = {}, {}
    for rid, req in reqs.items():
        items = [i for i in labelled if i["requisition_id"] == rid]
        texts = {i["item_id"]: lc.item_text(root, track == "real", split, i) for i in items}
        out = run_baseline({k: v for k, v in texts.items() if v is not None}, req, threshold)
        for iid, o in out.items():
            preds[iid], scores[iid] = o["verdicts"], o["rank_score"]
    return preds, scores, {"threshold": threshold, "dev_tuning_accuracy": round(dev_acc, 4)}


def redaction_leaks(root, track, split, labelled, tagged) -> dict:
    """Redaction is code only (no model), so the leak check reruns parse and redact here."""
    parsed, redacted = {}, {}
    for item in labelled:
        if not item.get("leaks"):
            continue
        doc = parse_text(item_path(root, track, split, item).read_bytes(), doc_id=item["item_id"])
        parsed[item["item_id"]] = doc.text
        redacted[item["item_id"]] = redact(doc)[0].text
    return leak_survival(labelled, parsed, redacted, tagged if track == "real" else set())


def evaluate_track(root, track, split, system, llm, settings, extract_prompt, ckpt_dir, limit, log):
    labels = load_labels(root, split, track)
    labelled = [i for i in labels if i.get("status") == "labelled"][: limit or None]
    missing = [i["item_id"] for i in labelled if not item_path(root, track, split, i).is_file()]
    if missing:
        raise EvalRefused(
            f"{len(missing)} {track} {split} item text(s) missing; render the sample first "
            "(external-data skill). No fallback to another track."
        )
    reqs = {rid: requisition(root, rid) for rid in sorted({i["requisition_id"] for i in labelled})}
    out: dict = {"skipped_items": sum(i.get("status") == "skipped" for i in labels)}
    if system == "pipeline":
        preds, scores, lines = run_pipeline(root, track, split, labelled, reqs, llm, settings,
                                            extract_prompt, ckpt_dir, log)  # fmt: skip
        shown = [sum(x["shown_quotes_verified"][k] for x in lines) for k in (0, 1)]
        out |= {
            "shown_quotes_verified": shown,
            "cap_hits": cap_hits(lines),
            "batch": batch_aggregates(lines),
            "stage_seconds_median": stage_medians(lines),
            "leaks": redaction_leaks(root, track, split, labelled, tagged_ids(root)),
        }
    else:
        preds, scores, tuning = run_bm25(root, track, split, labelled, reqs)
        out["bm25"] = tuning
    rows = rows_for(labelled, preds)
    out |= {
        "verdicts": verdict_metrics(rows),
        "precision_at_5": precision_block(labelled, scores, reqs),
    }
    if split == "dev":
        out["items"] = [
            {"item_id": i["item_id"], "requisition_id": i["requisition_id"],
             "score": scores.get(i["item_id"]),
             "label_score": label_score(i["verdicts"], reqs[i["requisition_id"]]),
             "verdicts": preds.get(i["item_id"], {})}
            for i in labelled
        ]  # fmt: skip
    return out


def main(argv: list[str] | None = None, llm=None, root: Path = ROOT) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--split", choices=["dev", "test"], required=True)
    p.add_argument("--track", choices=["real", "synthetic", "all"], default="all")
    p.add_argument("--system", choices=["pipeline", "bm25"], default="pipeline")
    p.add_argument("--model", default=None)
    p.add_argument("--unload", help="unload this model from Ollama first (one model in RAM)")
    p.add_argument("--no-extract", action="store_true", help="switch extract off (ADR-008)")
    p.add_argument("--label", help="run label (default from system, model and extract)")
    p.add_argument("--limit", type=int, help="first N labelled items per track (a quick check)")
    p.add_argument("--runs-dir", type=Path, default=root / "eval" / "runs")
    args = p.parse_args(argv)
    sha = git_sha(root)
    try:
        check_approval(root, args.split, sha)
    except EvalRefused as err:
        print(f"refused: {err}")
        return 2
    extract_prompt = None if args.no_extract else PROMPT
    settings, version = {}, None
    if args.system == "pipeline":
        if llm is None:
            from shortlistlens.cli import make_llm
            from shortlistlens.llm import DEFAULT_MODEL

            llm, transport, _cold, version = make_llm(args.model or DEFAULT_MODEL, args.unload)
        settings = llm.settings() | {"extract_prompt": extract_prompt, "match_prompt": MATCH_PROMPT}
    model = settings.get("model", "none")
    parts = [args.system]
    if args.system == "pipeline":
        parts += [model.replace(":", "_"), "extract-off" if args.no_extract else "extract-on"]
    label = args.label or "-".join(parts)
    ckpt_dir = args.runs_dir / f"{args.split}-{label}"
    tracks = ["real", "synthetic"] if args.track == "all" else [args.track]
    print("Screening aid evaluation. Numbers only; no resume text is printed.")
    start = time.perf_counter()
    results = {}
    try:
        for track in tracks:
            results[track] = evaluate_track(
                root, track, args.split, args.system, llm, settings, extract_prompt, ckpt_dir,
                args.limit, print,
            )  # fmt: skip
    except EvalRefused as err:
        print(f"refused: {err}")
        return 2
    record = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "git_sha": sha,
        "split": args.split,
        "system": args.system,
        "label": label,
        "settings": settings,
        "ollama_version": version,
        "thinking": False,
        "limit": args.limit,
        "today": {t: str(TODAY[t]) for t in tracks},
        "wall_seconds": round(time.perf_counter() - start, 1),
        "tracks": results,
    }
    args.runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = args.runs_dir / f"{stamp}-{args.split}-{sha}-{label}.json"
    out.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    for track, r in results.items():
        v = r["verdicts"]
        print(f"[{track}] accuracy {v['accuracy']['value']} {v['accuracy']['ci95']}, macro-F1 "
              f"{v['macro_f1']['value']} {v['macro_f1']['ci95']}, precision@5 "
              f"{r['precision_at_5']['mean']}, items {v['items']}")  # fmt: skip
    print(f"run file: {out.relative_to(root).as_posix() if out.is_relative_to(root) else out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
