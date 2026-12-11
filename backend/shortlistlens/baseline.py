"""BM25 keyword baseline (docs/EVAL.md): the bar every model change must beat on dev.

Each requirement's text is a query against the resume's chunks (lines, with long lines split
into sentences). A requirement is Met if its best chunk scores above a threshold tuned on dev,
otherwise Not shown; the baseline never says Partial. Candidates rank by the sum of their best
requirement scores. IDF comes from every chunk of every resume in the run, so it depends on the
set screened together. Pure Python, no model and no network.
"""

import math
import re
from collections import Counter

from .schemas import Requisition

K1, B = 1.5, 0.75
MAX_CHUNK = 300
_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#]*(?:\.[a-z0-9]+)*[+#]*")
_STOP = frozenset(
    "a an and are as at be by for from in into is it of on or our the their to was were with "
    "or similar such etc".split()
)
_SENTENCE = re.compile(r"(?<=[.!?;])\s+")


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


def chunks(text: str) -> list[tuple[int, int, str]]:
    """(start, end, text) for each non-empty line; lines over MAX_CHUNK split at sentences."""
    out = []
    for m in re.finditer(r"[^\n]+", text):
        line, base = m.group(0), m.start()
        if not line.strip():
            continue
        if len(line) <= MAX_CHUNK:
            out.append((base, m.end(), line))
            continue
        pos = 0
        for part in _SENTENCE.split(line):
            start = line.index(part, pos)
            pos = start + len(part)
            if part.strip():
                out.append((base + start, base + pos, part))
    return out


class BM25:
    def __init__(self, docs: list[list[str]]):
        self.n = len(docs)
        self.avgdl = sum(len(d) for d in docs) / self.n if self.n else 0.0
        df: Counter = Counter()
        for d in docs:
            df.update(set(d))
        self.idf = {t: math.log(1 + (self.n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def score(self, query: list[str], doc: list[str]) -> float:
        if not doc or not self.avgdl:
            return 0.0
        tf = Counter(doc)
        norm = K1 * (1 - B + B * len(doc) / self.avgdl)
        return sum(
            self.idf.get(t, 0.0) * tf[t] * (K1 + 1) / (tf[t] + norm) for t in set(query) if t in tf
        )


def run_baseline(texts: dict[str, str], req: Requisition, threshold: float) -> dict[str, dict]:
    """Per item: verdict, best score and best-chunk span per requirement, and the rank score."""
    parts = {iid: chunks(text) for iid, text in texts.items()}
    tokens = {iid: [tokenize(c[2]) for c in cs] for iid, cs in parts.items()}
    bm = BM25([t for ts in tokens.values() for t in ts])
    reqs = req.must_haves + req.nice_to_haves
    out = {}
    for iid in texts:
        verdicts, scores, spans = {}, {}, {}
        for r in reqs:
            q = tokenize(r.text)
            best, span = 0.0, None
            for (start, end, _), toks in zip(parts[iid], tokens[iid], strict=True):
                s = bm.score(q, toks)
                if s > best:
                    best, span = s, [start, end]
            scores[r.id] = round(best, 4)
            verdicts[r.id] = "met" if best > threshold else "not_shown"
            spans[r.id] = span if best > threshold else None
        out[iid] = {"verdicts": verdicts, "scores": scores, "spans": spans,
                    "rank_score": round(sum(scores.values()), 4)}  # fmt: skip
    return out


def tune_threshold(pairs: list[tuple[float, str]]) -> tuple[float, float]:
    """The threshold with the best accuracy on (best score, label verdict) pairs, lowest on ties.

    Met above the threshold, Not shown otherwise; a Partial label is wrong either way.
    """
    if not pairs:
        return 0.0, 0.0
    candidates = sorted({0.0, *(s for s, _ in pairs)})
    best_t, best_acc = 0.0, -1.0
    for t in candidates:
        hits = sum((s > t and lab == "met") or (s <= t and lab == "not_shown") for s, lab in pairs)
        acc = hits / len(pairs)
        if acc > best_acc:
            best_t, best_acc = t, acc
    return best_t, best_acc
