"""Eval metrics (docs/EVAL.md). Pure functions over ids, verdicts, scores and counts.

Rows are one (item, requirement) pair: the label verdict and the predicted verdict. A missing
or unjudged prediction is `unparsed` and always counts as wrong. Confidence intervals resample
items (profiles), not rows, as EVAL.md asks. Nothing here returns resume text.
"""

import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence

from shortlistlens.pipeline.score import score
from shortlistlens.schemas import RequirementVerdict, Requisition

CLASSES = ("met", "partial", "not_shown")
CAPS = {"experience": 8, "skills": 15, "projects": 5}  # extract_v2 schema caps (ADR-009)


def accuracy(rows: Sequence[dict]) -> float:
    return sum(r["label"] == r["pred"] for r in rows) / len(rows) if rows else 0.0


def macro_f1(rows: Sequence[dict]) -> float:
    """Mean F1 over the 3 label classes; a class absent from labels and predictions is skipped."""
    scores = []
    for c in CLASSES:
        tp = sum(r["label"] == c and r["pred"] == c for r in rows)
        fp = sum(r["label"] != c and r["pred"] == c for r in rows)
        fn = sum(r["label"] == c and r["pred"] != c for r in rows)
        if tp + fp + fn:
            scores.append(2 * tp / (2 * tp + fp + fn))
    return sum(scores) / len(scores) if scores else 0.0


def bootstrap_ci(
    rows: Sequence[dict],
    metric: Callable[[Sequence[dict]], float],
    draws: int = 1000,
    seed: int = 20261212,
) -> tuple[float, float]:
    """95% percentile interval, resampling items with replacement."""
    by_item: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_item[r["item_id"]].append(r)
    items = sorted(by_item)
    if not items:
        return 0.0, 0.0
    rng = random.Random(seed)  # noqa: S311 - a seeded resample, not security
    values = []
    for _ in range(draws):
        sample = [r for _ in items for r in by_item[rng.choice(items)]]
        values.append(metric(sample))
    values.sort()
    return round(values[int(0.025 * draws)], 4), round(
        values[min(int(0.975 * draws), draws - 1)], 4
    )


def rows_for(labels: Iterable[dict], preds: dict[str, dict[str, str]]) -> list[dict]:
    """Pair every labelled requirement with the prediction (or `unparsed`)."""
    rows = []
    for item in labels:
        if item.get("status") != "labelled":
            continue
        got = preds.get(item["item_id"], {})
        for v in item["verdicts"]:
            rows.append({
                "item_id": item["item_id"],
                "requisition_id": item["requisition_id"],
                "requirement_id": v["requirement_id"],
                "label": v["verdict"],
                "pred": got.get(v["requirement_id"], "unparsed"),
                "unsure": bool(v.get("unsure")),
            })  # fmt: skip
    return rows


def label_score(verdicts: Iterable[dict], req: Requisition) -> float:
    """The score the labels give, by the pipeline's own credit rule (LABELLING.md §7)."""
    tiers = {r.id: tier for r, tier in req.requirements()}
    vs = [
        RequirementVerdict(requirement_id=v["requirement_id"], tier=tiers[v["requirement_id"]],
                           verdict=v["verdict"])
        for v in verdicts
        if v["requirement_id"] in tiers
    ]  # fmt: skip
    return score(vs, req).score


def precision_at_k(model: dict[str, float], labels: dict[str, float], k: int = 5) -> float:
    """Share of the model's top k that the labels put in their top k (ties at the cut count)."""
    common = sorted(set(model) & set(labels))
    k = min(k, len(common))
    if not k:
        return 0.0
    top_model = sorted(common, key=lambda i: (-model[i], i))[:k]
    cut = sorted((labels[i] for i in common), reverse=True)[k - 1]
    return sum(labels[i] >= cut for i in top_model) / k


def cap_hits(lines: Iterable[dict]) -> dict[str, int]:
    """Resumes whose extract output hit each cap (8 jobs, 15 skills, 5 projects)."""
    out = dict.fromkeys(CAPS, 0) | {"resumes_any": 0, "resumes": 0}
    for line in lines:
        counts = line.get("extract_returned") or {}
        if not counts:
            continue
        out["resumes"] += 1
        hit = [s for s, cap in CAPS.items() if counts.get(s, 0) >= cap]
        for s in hit:
            out[s] += 1
        out["resumes_any"] += bool(hit)
    return out


def leak_survival(
    labels: Iterable[dict],
    parsed: dict[str, str],
    redacted: dict[str, str],
    tagged: set[str],
) -> dict:
    """How many labelled leak spans are still in the redacted text (counts only).

    Spans index the parsed text; the redacted text has other offsets, so each leak string is
    counted: of n labelled copies, min(n, copies left in the redacted text) survived.
    """

    def blank() -> dict:
        return {"items_with_leaks": 0, "items_any_surviving": 0, "spans": 0,
                "spans_surviving": 0}  # fmt: skip

    total, tag = blank(), blank()
    by_code: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for item in labels:
        iid = item["item_id"]
        if item.get("status") != "labelled" or not item.get("leaks") or iid not in redacted:
            continue
        groups = Counter(
            (leak["code"], parsed[iid][slice(*leak["span"])]) for leak in item["leaks"]
        )
        survived = 0
        for (code, text), n in groups.items():
            left = min(n, redacted[iid].count(text))
            by_code[code][0] += left
            by_code[code][1] += n
            survived += left
        for bucket in [total] + ([tag] if iid in tagged else []):
            bucket["items_with_leaks"] += 1
            bucket["items_any_surviving"] += bool(survived)
            bucket["spans"] += sum(groups.values())
            bucket["spans_surviving"] += survived
    return total | {"by_code": dict(sorted(by_code.items())), "tagged": tag}


def cohen_kappa(rows: Sequence[dict]) -> float:
    """Cohen's kappa between `label` and `pred` over the 3 classes (1.0 = perfect)."""
    n = len(rows)
    if not n:
        return 0.0
    observed = accuracy(rows)
    a = Counter(r["label"] for r in rows)
    b = Counter(r["pred"] for r in rows)
    expected = sum(a[c] * b[c] for c in set(a) | set(b)) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def self_consistency(original: Iterable[dict], relabel: Iterable[dict], family_of: dict) -> dict:
    """Agreement of a re-label with the labels of record (LABELLING.md §9); counts only."""
    first = {i["item_id"]: i for i in original if i.get("status") == "labelled"}
    rows, leak_same, items = [], 0, 0
    for item in relabel:
        if item.get("status") != "labelled" or item["item_id"] not in first:
            continue
        items += 1
        old = first[item["item_id"]]
        new = {v["requirement_id"]: v["verdict"] for v in item["verdicts"]}
        for v in old["verdicts"]:
            pred = new.get(v["requirement_id"], "missing")
            rows.append({"item_id": item["item_id"], "family": family_of[old["requisition_id"]],
                         "label": v["verdict"], "pred": pred})  # fmt: skip
        leak_same += {x["code"] for x in old["leaks"]} == {x["code"] for x in item["leaks"]}
    swaps = sum({r["label"], r["pred"]} == {"met", "not_shown"} for r in rows)
    return {
        "items": items,
        "pairs": len(rows),
        "exact_agreement": round(accuracy(rows), 4),
        "cohen_kappa": round(cohen_kappa(rows), 4),
        "by_family": {
            f: round(accuracy([r for r in rows if r["family"] == f]), 4)
            for f in sorted({r["family"] for r in rows})
        },  # fmt: skip
        "met_not_shown_swaps": swaps,
        "leak_codes_identical_items": leak_same,
    }


def median_or_none(values: Sequence[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None
