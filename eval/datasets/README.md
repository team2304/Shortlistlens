# Eval datasets

## Track S (synthetic)
- **Made by:** `uv run python -I scripts/synthetic/generate.py --seed 20261212` (generator version 1), from the hand-written templates in `scripts/synthetic/templates.py`. No model wrote any of the text, and no real person's text was used.
- **Contents:** 30 resumes, 10 for each eval requisition in `eval/requisitions/`. Files are `dev/s-<family>-NN.txt` and `test/s-<family>-NN.txt`.
- **Split:** fixed by index, dev 20 / test 10. Python backend and JavaScript frontend are 7/3; QA is 6/4. Items never move between splits.
- **Reference date:** 2026-06-30. "present" in any track S resume means June 2026.
- **Planted truth:** `planted.json`:
  - the intended verdict per requirement;
  - the strength (strong, partial or weak);
  - every planted feature with the exact text it sits in: identity markers, project depth 0–3, overlapping full-time roles, a full-time role before graduation, a copied project pair, the same applicant twice, a 25-technology skill dump, two injection styles and career gaps.
  - The labeller never reads this file (docs/LABELLING.md §1).
- **Formats:** text only in Phase 1. PDF and DOCX renders come with Phase 2 parsing. Every tracked PDF or DOCX must be listed in `renders.json` with its SHA-256 and its source `.txt` (`scripts/checks/render_manifest.py`).
- **Identities:** all invented. Emails are at example.com, phones use the fictional patterns, and handles start with `sl-demo-`.

## Track R (real)
Ids and aggregates only, in `real/`. The texts live in the gitignored `data/external/` (ADR-006, docs/DATASETS.md).
