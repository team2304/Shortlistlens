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

Caveats:
- The same model labelled both times, under a detailed guide. High self-agreement shows the guide is applied consistently; it is not agreement with a human recruiter.
- Timing: this re-label session ran after the BM25 dev run was written, which departs from LABELLING.md §1 ("all labelling finishes before the first dev eval run"). The labeller was told not to read `eval/runs/` or this file, and reported reading only the guide, the requisitions, the batch list and the 10 texts. The labels of record (dev and test) were all written before any eval run.
- 4 of these 10 items were also touched by the 2026-12-12 guide-ruling re-label, so their first labels are already the second reading for some requirements.

## Measurement notes
- BM25 scores the parsed text, not the redacted text the pipeline sees. Names, college or age words can feed its rank score, so the two systems don't get identical input. BM25 is a keyword baseline for verdict agreement, not a fairness reference.
- Leak survival counts a labelled leak as removed only if its whole labelled string is gone from the redacted text. A partial redaction (city removed, country kept) counts as removed, so the leak rate is a lower bound.
- The pipeline dev run resumes from checkpoints across commits. Pipeline code (parse, redact, match, score, prompts) was unchanged between the start and end of each run below; only docs, tests and the eval runner changed.

## Not run yet
- Redaction leak rate on real profiles: measured by the pipeline run below once it finishes; until then the README's redaction claim is a design statement, not a measured result.
- qwen3.5:4b, and 9b with extract on: about 2–3 h of CPU each on the 60 dev items.
- Real-track fairness swaps (plan task 12).
- Test split: Phase 7 only, with Talent Head approval (hard rule 9).
