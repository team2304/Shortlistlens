# ShortlistLens

**A local-first AI screening copilot that reads resumes the way a senior recruiter does, shows the evidence for every judgement, and leaves every decision to a human.**

Status: in development. Phase 1 (evaluation foundation) is under way: a CLI pipeline (parse → redact → local LLM match → score in code) with batch mode, and labelled dev and test sets. There is no UI yet.

**Runs CPU-only.** On the owner's laptop (no GPU), qwen3.5:9b takes about 1.5–3 minutes per resume, so the target is batch mode: 50 resumes overnight with progress shown and resume-on-restart (`python -m shortlistlens.cli batch`).

## What it will do
For one requisition at a time: a requirement-by-requirement verdict with a verbatim quote from the resume, a project-depth read, consistency checks phrased as questions to ask, consent-gated verification of public GitHub and certificate pages, interview probe questions, and a ranked shortlist the recruiter can override, with an audit log. Nothing is ever decided, sent or rejected automatically.

## Privacy
- Runs on your own machine. Resume text is processed only by local models (Ollama); it is never sent to a cloud or free LLM API.
- This repository contains no real person's resume text. Tests, screenshots and the demo use synthetic resumes.
- Names, contact details, gender words, college and city are redacted before anything is scored. How often a labelled protected attribute survives redaction on real profiles is measured in [eval/RESULTS.md](eval/RESULTS.md).

## How quality is measured (honesty statement)
The evaluation labels are written by an AI reviewer (labeller: `talent-head (AI)`, a fictional senior-recruiter persona run on a different, larger model than the one under test), **not by a human recruiter**. The reviewer labels blind to the tool's output; the test labels were written before any evaluation run. Re-labelling 10 real profiles in a fresh session gave 0.988 exact agreement (Cohen's kappa 0.978). That shows the guide is applied consistently; it is not agreement with a human. Results come only from recorded runs: see [eval/RESULTS.md](eval/RESULTS.md).

**First dev numbers (real profiles, 40 items; tuning split, not a final result):** the BM25 keyword baseline agrees with the labels on 0.656 of requirement judgements [95% CI 0.591–0.719], macro-F1 0.449.

**Real data.** Headline accuracy is measured on 60 candidate profiles and 3 job ads from the public [Djinni Recruitment Dataset](https://aclanthology.org/2024.unlp-1.2) (Drushchak and Romanyshyn, 2024; MIT licence), downloaded by `scripts/data/fetch_external.py` at a pinned revision and checked by SHA-256. They are not stored in this repository and never appear in screenshots or the demo. Djinni is a Ukrainian IT job platform whose profiles are anonymous by design; they are short and in English, so results may not carry over to full multi-page resumes or to other markets such as India. To label these public profiles, the LLM reviewer read them through a hosted API; ShortlistLens itself processes resume text with local models only.

**Synthetic data.** Planted checks (overlapping roles, copied text, hidden instructions), fairness swap tests and the demo use synthetic resumes, because they need a known right answer or must be publishable.

