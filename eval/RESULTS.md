# Results

Every number here comes from a recorded run in `eval/runs/` (ids and numbers only). Labels: Talent Head (AI), blind to model output (see the README honesty statement). Headline track: real (Djinni profiles); synthetic is reported with the gap. CPU only, owner's laptop.

## Dev split (tuning allowed; not a final result)

Agreement and macro-F1 are over all labelled (item, requirement) pairs, with 95% bootstrap intervals from 1,000 resamples of profiles. precision@5 is the mean over the 3 requisitions.

| Run | Track | Items | Agreement [95% CI] | Macro-F1 [95% CI] | Agreement w/o unsure | p@5 | Shown quotes verified | s / resume (median) | Run file |
|---|---|---|---|---|---|---|---|---|---|
| BM25 baseline (threshold tuned on dev) | real | 40 | 0.656 [0.591, 0.719] | 0.449 [0.398, 0.491] | 0.712 | 0.60 | n/a | <1 | `20261212-0603-dev-0bb46c6-bm25.json` |
| BM25 baseline | synthetic | 20 | 0.663 [0.575, 0.744] | 0.498 [0.437, 0.541] | 0.695 | 1.00 | n/a | <1 | same |

BM25 can only say Met or Not shown, so every Partial label counts against it. Its macro-F1 is the fairer comparison.

## Self-consistency of the labels
10 real dev items (4 Python, 3 JS, 3 QA; seeded), re-labelled in a fresh session with no access to the first labels (`scripts/eval/self_consistency.py`):

| Pairs | Exact agreement | Cohen's kappa | By family (py / js / qa) | met ↔ not_shown swaps | Items with identical leak codes |
|---|---|---|---|---|---|
| 80 | 0.988 | 0.978 | 0.969 / 1.00 / 1.00 | 0 | 9 of 10 |

Caveat: the same model labelled both times, under a detailed guide. High self-agreement shows the guide is applied consistently; it is not agreement with a human recruiter.

## Not run yet
- qwen3.5:4b, and 9b with extract on: about 2–3 h of CPU each on the 60 dev items.
- Real-track fairness swaps (plan task 12).
- Test split: Phase 7 only, with Talent Head approval (hard rule 9).
