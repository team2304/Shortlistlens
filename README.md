# ShortlistLens

**A local-first AI screening copilot that reads resumes the way a senior recruiter does, shows the evidence for every judgement, and leaves every decision to a human.**

Status: in development. Working today: a local recruiter web app and a CLI on one pipeline (parse .txt/.docx/.pdf → redact → local LLM extract and match → score in code), batch mode, and labelled dev and test sets for evaluation. Project depth, consistency questions and verification are later phases.

**Runs CPU-only.** On the owner's laptop (no GPU), qwen3.5:9b takes about 1.5–3 minutes per resume, so the target is batch mode: 50 resumes overnight with progress shown and resume-on-restart (`python -m shortlistlens.cli batch`).

## Run it
Needs Python 3.12, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) with `qwen3.5:9b` pulled.

```
uv sync
uv run python -m shortlistlens.api.app      # opens on http://127.0.0.1:8799/
```

In the app: **Load demo requisition**, then **Add synthetic demo resumes** (or upload your own .txt, .docx or .pdf). Each resume is redacted on upload and screened in the background by the local model. Click a candidate to see each requirement's verdict with its verbatim quote highlighted in the redacted resume. Override any verdict (a reason is required), dismiss the AI result, record your own decision, read the audit log and export the shortlist as CSV.

![Shortlist: evidence counts first, code-computed score second (synthetic demo set)](docs/screenshots/shortlist.jpg)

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

**First dev numbers (real profiles, 40 items; tuning split, not a final result):** the BM25 keyword baseline agrees with the labels on 0.656 of requirement judgements [95% CI 0.591–0.719], macro-F1 0.449.

**Real data.** Headline accuracy is measured on 60 candidate profiles and 3 job ads from the public [Djinni Recruitment Dataset](https://aclanthology.org/2024.unlp-1.2) (Drushchak and Romanyshyn, 2024; MIT licence), downloaded by `scripts/data/fetch_external.py` at a pinned revision and checked by SHA-256. They are not stored in this repository and never appear in screenshots or the demo. Djinni is a Ukrainian IT job platform whose profiles are anonymous by design; they are short and in English, so results may not carry over to full multi-page resumes or to other markets such as India. To label these public profiles, the LLM reviewer read them through a hosted API; ShortlistLens itself processes resume text with local models only.

**Synthetic data.** Planted checks (overlapping roles, copied text, hidden instructions), fairness swap tests and the demo use synthetic resumes, because they need a known right answer or must be publishable.

