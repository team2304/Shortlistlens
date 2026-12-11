# ShortlistLens

**A local-first AI screening copilot that reads resumes the way a senior recruiter does, shows the evidence for every judgement, and leaves every decision to a human.**

Status: in development (Phase 0, setup).

## What it will do
For one requisition at a time: a requirement-by-requirement verdict with a verbatim quote from the resume, a project-depth read, consistency checks phrased as questions to ask, consent-gated verification of public GitHub and certificate pages, interview probe questions, and a ranked shortlist the recruiter can override, with an audit log. Nothing is ever decided, sent or rejected automatically.

## Privacy
- Runs on your own machine. Resume text is processed only by local models (Ollama); it is never sent to a cloud or free LLM API.
- This repository contains synthetic data only. No real candidate data is stored or committed.
- Names, contact details, gender words, college and city are redacted before anything is scored.

## How quality is measured (honesty statement)
The evaluation labels are written by an AI reviewer (labeller: `talent-head (AI)`, a fictional senior-recruiter persona run on a different, larger model than the one under test), **not by a human recruiter**. The reviewer labels blind to the tool's output, and its self-consistency on re-labelled items will be reported here. Results will be added only from recorded evaluation runs.

