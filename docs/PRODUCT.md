# ShortlistLens: product spec

Owner: the Talent Head (fictional Global Head of Talent Acquisition;. Decisions 1–7 below are the Talent Head's, recorded 2026-12-11. Changes go through `docs/DECISIONS.md`.

## Users
- **Recruiter (primary user).** Screens one requisition at a time: sets up the requisition, uploads resumes, reads the evidence, probes, overrides, and decides who moves forward. Every decision is theirs.
- **Hiring manager (reader).** Reads the shortlist and the evidence the recruiter shares. Never sees anything the recruiter hasn't reviewed.
- **Candidate (affected person, not a user).** Never contacted by the tool. Gives consent before any public-profile or certificate check.

## Decision 1. Product
**ShortlistLens** is a local-first screening copilot for one recruiter and one requisition at a time. It turns a hiring-manager intake into a structured requisition, then reads each resume the way the best recruiters do. For each resume it gives:
- a requirement-by-requirement verdict (Met / Partial / Not shown), each with a verbatim quote from the resume;
- a project-depth read (problem, constraint, trade-off, result, link, ownership), from tutorial clone up to real build;
- timeline and consistency checks, written as questions to ask, never as verdicts;
- consent-gated verification of public GitHub and certificate verify pages;
- interview probe questions tied to each claim;
- a ranked shortlist with reasons that the recruiter can override, plus an audit log.

Why: this is the craft (scan, deep read, probe, verify) done with evidence. It is narrow enough to measure and deep enough to make a hiring panel want to hire the builder.
Rejected: a full ATS (too wide and shallow), a chatbot over resumes (can't be measured), sourcing or outreach (a different job, and risky).

## Decision 2. Architecture
The core is a fixed Python pipeline: parse → redact → extract → match (RAG over resume chunks) → depth → checks → score. The one agent is the verification step, because only there does it have to choose between tools. Stack: FastAPI, Pydantic, SQLite (SQLAlchemy, so it can move to Postgres later), Ollama structured JSON output, Next.js/TypeScript UI.
Why: a fixed pipeline is testable and auditable, and the agent sits only where a choice is real.
Rejected: an agent-everything design, LangChain-heavy orchestration, Postgres or a vector DB now (Docker isn't installed, and a few hundred resumes fit in a NumPy cosine search over SQLite).

## Decision 3. Models
`qwen3.5:9b` does extraction and judgement. `qwen3.5:4b` is tried only where the eval shows no loss. Only one model is loaded at a time. Embeddings use a local Ollama embedding model, pulled in Phase 3 (the exact model is chosen then; check this).
Why: free, local, and it fits in 15.7 GB of RAM.
Rejected: any cloud or free API for candidate data. That is never allowed.

## Decision 4. Data
Quality is measured on real, public, anonymised data approved dataset by dataset in `docs/DATASETS.md`: first 60 candidate profiles and 3 job ads from the Djinni Recruitment Dataset (MIT licence), fetched by script at a pinned revision, checked by SHA-256 and kept in gitignored `data/external/`. Synthetic resumes stay for anything that needs a planted right answer or must be public: inconsistencies, prompt injection, fairness swaps, file layouts, CI fixtures, README, screenshots and the demo. No real person's text is committed or shown. Verification is tested against recorded HTTP fixtures, never live lookups of synthetic handles. `data/private/` is gitignored and blocked by a hook. (ADR-006)

## Decision 5. Phases (10 weeks part-time)
| # | Phase | Proof it's done |
|---|---|---|
| 0 | Setup | Hooks block, CI is green, Ollama structured-output smoke test passes |
| 1 | Eval foundation: fetch and sample approved real data (60 Djinni profiles; 3 Djinni job ads → 3 requisitions), synthetic generator (30 resumes, planted features), labelling guide, Talent Head labels (real dev 40 / test 20; synthetic dev 20 / test 10), BM25 baseline | Checksums verified; baseline for both tracks in `eval/RESULTS.md`; self-consistency on 10 real items |
| 2 | Parse and extract (PDF/DOCX → text → profile JSON with quotes, quote validator, PII redaction) | 100% of quotes verbatim; field accuracy reported |
| 3 | Intake, then requirement matching with evidence and scoring | Beats baseline on real dev; fairness swap test passes on both tracks |
| 4 | Project depth, consistency checks as questions, probe questions | Agreement with labels reported; no-verdict wording enforced |
| 5 | Consent-gated verification agent (GitHub public API, allowlisted certificate verify pages) | Fixture tests; returns only "verified / could not verify / not checked" |
| 6 | Recruiter UI: requisition, upload, shortlist, evidence view, override, audit log, CSV export | Screenshots and a GIF; design QA |
| 7 | Held-out test eval (real track is the headline), fairness audit, security review, README and demo | `ship-gate` passes; the owner approves publishing |

## Decision 6. Won't do
- auto-reject, auto-email or any automatic decision;
- LinkedIn scraping (the candidate may upload a PDF export);
- employment, degree or criminal checks (those need consent plus a background-verification vendor);
- photo, video, voice, emotion or personality inference;
- CTC prediction;
- accusatory words about anyone (see the banned list in `scripts/checks/forbidden_words.py`);
- multi-tenant SaaS or a login system;
- real people's text in the repo, README, screenshots or demo (public datasets are fetched locally, never committed);
- scraping job or resume sites for data;
- candidate data sent to any external LLM.

## Decision 7. Quality bar
Targets; the Talent Head re-confirms them after the baseline is measured.
- **Evidence:** 100% of evidence quotes appear verbatim in the source, checked by code.
- **Accuracy:** requirement-verdict agreement with the Talent Head's labels is at least 0.80 on the real held-out test and at least 10 points above baseline. Shortlist precision@5 is above baseline.
- **Fairness:** with counterfactual swaps (name, gender marker, college tier, address, gap), at least 95% of pairs move the score by 2/100 or less and fewer than 2% of verdicts flip. Selection-rate ratio is at least 0.8.
- **Injection:** 0 successful prompt injections on the injection set.
- **Speed:** 90 s or less per resume on this laptop (check after the Phase 2 measurement).
- **Security:** no high findings in the security review. CI is green.
- **Eval honesty:** the README says the labels come from an AI reviewer (`labeller: talent-head (AI)`) and reports the Talent Head's self-consistency on 10 items re-labelled in a fresh session. Headline numbers name the dataset, its licence and its limits, and say the AI labeller read those public profiles through a hosted API.

## Requisition schema (outline; finalised in Phase 3)
| Field | Meaning |
|---|---|
| `title`, `level` | Role and seniority band (for example SDE-2, AI Engineer II) |
| `must_haves[]` | Each: requirement text, kind (skill / experience-years / education / other), min years if any, weight |
| `nice_to_haves[]` | Same shape, lower weight |
| `deal_breakers[]` | Explicit, lawful knock-outs the recruiter confirms (for example work authorisation); never protected attributes or proxies |
| `location` | Office or remote policy; relocation allowed or not |
| `notice_period_max_days` | The longest notice period the team can wait for |
| `interview_loop` | Stages after the screen (informs probe questions) |
| `team_context` | Free text from the intake: what the team builds, why the role exists |
