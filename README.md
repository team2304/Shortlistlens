# ShortlistLens

[![ci](https://github.com/team2304/shortlistlens/actions/workflows/ci.yml/badge.svg)](https://github.com/team2304/shortlistlens/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Runs locally](https://img.shields.io/badge/LLM-local%20(Ollama)-2f6b45)

**A local-first AI screening copilot that reads resumes the way a senior recruiter does, shows the evidence for every judgement, and leaves every decision to a human.**

![Shortlist: evidence counts first, code-computed score second (synthetic demo set)](docs/screenshots/shortlist.jpg)

## Highlights
- **Evidence for every verdict.** Each requirement gets Met / Partial / Not shown with a verbatim quote from the resume. Code checks every quote against the source (100% of shown quotes verified in evaluation runs).
- **Bias guard before the model.** Names, contact details, gender words, age, addresses and college names are redacted before anything is scored. Scores are computed by code from verdicts, never by the model.
- **The human decides.** The recruiter can override any verdict (a reason is required), dismiss the AI result and record their own decision. Every action goes to an append-only audit log, and the shortlist exports to CSV. Nothing rejects or contacts a candidate.
- **Private by design.** Resumes are processed only by a local model (Ollama, qwen3.5:9b) on 127.0.0.1. No cloud LLM, no raw files stored.
- **Measured, not claimed.** On 40 real public profiles (dev split), verdict agreement with the labels is **0.747** [95% CI 0.688–0.797] against **0.656** for a BM25 keyword baseline (preliminary; the labels are AI-made, see below).
- **Engineered carefully.** 470+ tests, continuous integration, and security and fairness reviews whose findings are fixed in the history.

Status: in development. Working today: the recruiter web app and a CLI on one pipeline (parse .txt/.docx/.pdf → redact → local LLM extract and match → score in code), batch mode, and labelled dev and test sets. Project-depth reads, consistency questions, verification and the held-out test evaluation are on the roadmap.

**Runs CPU-only.** On a laptop with no GPU, qwen3.5:9b takes about 1.5–3 minutes per resume, so batch mode is the target: 50 resumes overnight with progress shown and resume-on-restart (`python -m shortlistlens.cli batch`).

## Run it
Needs Python 3.12, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) with `qwen3.5:9b` pulled.

```
uv sync
uv run python -m shortlistlens.api.app      # opens on http://127.0.0.1:8799/
```

In the app: **Load demo requisition**, then **Add synthetic demo resumes** (or upload your own .txt, .docx or .pdf). Each resume is redacted on upload and screened in the background by the local model. Click a candidate to see each requirement's verdict with its verbatim quote highlighted in the redacted resume. Override any verdict (a reason is required), dismiss the AI result, record your own decision, read the audit log and export the shortlist as CSV.

![Evidence view: each requirement with the AI verdict, the verbatim quote and an override (synthetic resume)](docs/screenshots/evidence-view.jpg)

- Data lives in your local app-data folder (`%LOCALAPPDATA%\ShortlistLens`; set `SHORTLISTLENS_HOME` to change it). Raw files are not stored, only the redacted text.
- The server listens on 127.0.0.1 only. `SHORTLISTLENS_PORT` changes the port.
- CLI: `uv run python -m shortlistlens.cli demo` (the synthetic demo set with its checks) or `... cli batch` for overnight runs.

## What it does, and will do
Today: a requirement-by-requirement verdict (Met / Partial / Not shown / Not judged) with a verbatim quote checked by code, a code-computed fit score, and a ranked shortlist the recruiter can override, with an audit log and CSV export.

Planned: a project-depth read, consistency checks phrased as questions to ask, consent-gated verification of public GitHub and certificate pages, and interview probe questions. Nothing is ever decided, sent or rejected automatically.

## Privacy
- Runs on your own machine. Resume text is processed only by local models (Ollama); it is never sent to a cloud or free LLM API.
- This repository contains no real person's resume text. Tests, screenshots and the demo use synthetic resumes.
- Names, contact details, gender words, college and city are redacted before anything is scored. How often a labelled protected attribute survives redaction on real profiles is measured in [eval/RESULTS.md](eval/RESULTS.md).

## How quality is measured (honesty statement)
The evaluation labels are written by an AI reviewer (labeller: `talent-head (AI)`, a fictional senior-recruiter persona run on a different, larger model than the one under test), **not by a human recruiter**. The reviewer labels blind to the tool's output; the test labels were written before any evaluation run. Re-labelling 10 real profiles in a fresh session gave 0.988 exact agreement (Cohen's kappa 0.978). That shows the guide is applied consistently; it is not agreement with a human. Results come only from recorded runs: see [eval/RESULTS.md](eval/RESULTS.md).

**First dev numbers (real profiles, 40 items; tuning split, not a final result):** the BM25 keyword baseline agrees with the labels on 0.656 of requirement judgements [95% CI 0.591–0.719], macro-F1 0.449. The local pipeline (qwen3.5:9b, extract off) agrees on 0.747 [0.688–0.797], macro-F1 0.649, with 102 of 102 shown quotes verified. That run is preliminary: it is not yet in `eval/RESULTS.md` and has not been through the eval review.

**Real data.** Headline accuracy is measured on 60 candidate profiles and 3 job ads from the public [Djinni Recruitment Dataset](https://aclanthology.org/2024.unlp-1.2) (Drushchak and Romanyshyn, 2024; MIT licence), downloaded by `scripts/data/fetch_external.py` at a pinned revision and checked by SHA-256. They are not stored in this repository and never appear in screenshots or the demo. Djinni is a Ukrainian IT job platform whose profiles are anonymous by design; they are short and in English, so results may not carry over to full multi-page resumes or to other markets such as India. To label these public profiles, the LLM reviewer read them through a hosted API; ShortlistLens itself processes resume text with local models only.

**Synthetic data.** Planted checks (overlapping roles, copied text, hidden instructions), fairness swap tests and the demo use synthetic resumes, because they need a known right answer or must be publishable.

## Team
- **Harshith Sakhamuri** ([@harshithsakhamuri](https://github.com/harshithsakhamuri))
- **Basha sk** ([@Basha495](https://github.com/Basha495))

## Licence
MIT, see [LICENSE](LICENSE).

