"""BM25 baseline (EVAL.md): Met if the top chunk scores above a dev-tuned threshold."""

import pytest
from shortlistlens.baseline import BM25, chunks, run_baseline, tokenize, tune_threshold
from shortlistlens.schemas import Requisition

REQ = Requisition.model_validate(
    {
        "id": "req-x",
        "title": "Backend",
        "level": "Mid",
        "must_haves": [
            {"id": "mh-api", "text": "Built REST APIs with Django or FastAPI", "kind": "skill",
             "min_years": None, "weight": 4},
            {"id": "mh-sql", "text": "Worked with PostgreSQL databases", "kind": "skill",
             "min_years": None, "weight": 3},
        ],
        "nice_to_haves": [],
        "deal_breakers": [],
        "location": "Remote",
        "notice_period_max_days": 30,
        "interview_loop": ["Screen"],
        "team_context": "A team.",
    }
)  # fmt: skip
A = "Python Developer\nBuilt REST APIs in Django for orders.\nWrote PostgreSQL migrations.\n"
B = "Designer\nMade posters and logos.\nRan a print shop.\n"


def test_tokenize_lowercases_and_keeps_tech_tokens():
    assert tokenize("Built REST APIs with C++, C# and Node.js!") == [
        "built", "rest", "apis", "c++", "c#", "node.js"]  # fmt: skip


def test_chunks_are_lines_and_long_lines_split_on_sentences():
    long = "First sentence here. " * 20
    assert chunks("a b\n\nc d\n") == [(0, 3, "a b"), (5, 8, "c d")]
    parts = chunks(long)
    assert len(parts) > 1 and all(long[s:e] == t for s, e, t in parts)


def test_bm25_ranks_the_matching_chunk_first():
    docs = [tokenize(t) for t in ["django rest apis", "posters and logos", "postgresql"]]
    bm = BM25(docs)
    q = tokenize("REST APIs Django")
    scores = [bm.score(q, d) for d in docs]
    assert scores[0] > scores[2] >= scores[1] == 0


def test_run_baseline_marks_met_above_the_threshold_and_ranks_by_sum():
    out = run_baseline({"a": A, "b": B}, REQ, threshold=0.5)
    assert out["a"]["verdicts"] == {"mh-api": "met", "mh-sql": "met"}
    assert out["b"]["verdicts"] == {"mh-api": "not_shown", "mh-sql": "not_shown"}
    assert out["a"]["rank_score"] > out["b"]["rank_score"]
    s, e = out["a"]["spans"]["mh-api"]
    assert "Django" in A[s:e]


def test_tune_threshold_maximises_accuracy_and_prefers_the_lowest_on_ties():
    pairs = [(0.1, "not_shown"), (0.2, "not_shown"), (0.9, "met"), (1.5, "met"), (0.95, "partial")]
    t, acc = tune_threshold(pairs)
    assert 0.2 <= t < 0.9 and acc == pytest.approx(4 / 5)
    assert tune_threshold([])[0] == 0.0
