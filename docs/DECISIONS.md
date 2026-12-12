# Decision log (ADRs)

Format: `ADR-NNN · date · decision · why · rejected`. Append only; to change a decision, add a new ADR that names the one it replaces. Don't relitigate a recorded decision without new evidence.

---

**ADR-001 · 2026-12-11 · Product: a local-first screening copilot for one recruiter and one requisition**
- Decision: ShortlistLens gives a requirement-by-requirement verdict with verbatim quotes, a project-depth read, consistency checks phrased as questions, consent-gated verification of public GitHub and certificate pages, probe questions, and a ranked shortlist the recruiter can override, with an audit log.
- Why: it is the recruiter's craft (scan, deep read, probe, verify) done with evidence; narrow enough to measure, deep enough to impress a hiring panel.
- Rejected: a full ATS (too wide and shallow); a chatbot over resumes (can't be measured); sourcing or outreach (a different job, and risky).

**ADR-002 · 2026-12-11 · Architecture: fixed pipeline, one agent only for verification**
- Decision: parse → redact → extract → match (RAG over resume chunks) → depth → checks → score, in Python; the only agent is the verification step. FastAPI, Pydantic, SQLAlchemy + SQLite, Ollama structured output, Next.js UI.
- Why: a fixed pipeline is testable and auditable; the agent sits only where it must choose between tools.
- Rejected: agent-everything; LangChain-heavy orchestration; Postgres or a vector DB now (no Docker; a few hundred resumes fit NumPy cosine search over SQLite).

**ADR-003 · 2026-12-11 · Models: local Ollama only**
- Decision: `qwen3.5:9b` for extraction and judgement; `qwen3.5:4b` only where the eval shows no loss; one model loaded at a time; a local Ollama embedding model chosen in Phase 3.
- Why: free, local, fits 15.7 GB RAM.
- Rejected: any cloud or free API for candidate data, ever.

**ADR-004 · 2026-12-11 · Data: synthetic only in the repo**
- Decision: only synthetic resumes and job descriptions, with planted features recorded in a manifest; verification tested on recorded HTTP fixtures; `data/private/` gitignored and blocked by a hook.
- Why: no real candidate data can leak, and planted features make the eval meaningful.
- Rejected: public resume datasets of real people.

**ADR-005 · 2026-12-11 · Tooling on Windows: run Python tools as modules**
- Decision: run pytest, pre-commit and detect-secrets as `python -m …` inside `uv run`, not via their `.exe` launchers. Hooks are Python scripts called with `python`.
- Why: Windows application control on the owner's laptop blocks newly created `.exe` launchers in the virtual environment (`pytest.exe` was refused); `python -m` works and behaves the same in CI.
- Rejected: changing the system security policy.

**ADR-006 · 2026-12-11 · Data: real public data measures quality; synthetic data plants known truth (replaces ADR-004)**
- Decision: headline quality numbers come from real, public, anonymised data approved one dataset at a time in `docs/DATASETS.md`, first the Djinni Recruitment Dataset (English candidate profiles and job ads, MIT licence), fetched by script at a pinned revision with a SHA-256 check into gitignored `data/external/`. Synthetic data stays for whatever needs a planted right answer or must be public: inconsistencies, prompt injection, fairness swaps, file layouts, CI fixtures, README, screenshots and demo. The repo never holds real people's text. The labelling reviewer may read only the filtered evaluation sample, never raw dumps or `data/private/`. Real-data labels come from the talent-head (AI) and are disclosed in the README.
- Why: new evidence since ADR-004: the owner asked for real data, and the 2026-12-11 dataset review found a source that is anonymous by platform policy, shared by the platform with the researchers (not scraped), screened for contact details, ungated and MIT-licensed. Synthetic-only numbers flatter the model and are weak evidence.
- Rejected: staying synthetic-only; scraped resume sets (LiveCareer via Kaggle, ResumeAtlas, Indeed NER): no consent, contact details present; LLM-scored match sets: no human ground truth; LinkedIn- or Google-Jobs-scraped postings; committing any real text; real data in the demo.

**ADR-007 · 2026-12-11 · Build order: a walking skeleton before the eval foundation**
- Decision: the first product code is a CLI-only walking skeleton: parse text, redact, one extraction call, one match call covering every requirement, and a score computed in code from verdicts and weights (at most 3 LLM calls per resume), with every quote verified by `quote_in_source()`. It runs on two sets with separate jobs. The shown demo uses 5 synthetic resumes in `data/synthetic/demo/` (strong, partial, weak, one with protected-attribute markers, one with a hidden instruction plus its clean twin). The real proof runs locally on a 5-profile `smoke` split of djinni-cv-en, disjoint from the 60 evaluation profiles; only ids and aggregates are committed. The requisition is the Talent Head's own Python Backend Engineer (mid-level) intake, not one of the 3 eval requisitions. Acceptance: 100% verbatim quotes on all 10 resumes, planted markers proven gone before the scoring call, identical verdicts for the injection twin, time per resume printed, and no accuracy claims. Phase 1 (eval foundation) follows.
- Why: an end-to-end slice shows early whether the 90 s per resume budget and the quote verification hold on real text, before labels and eval harnesses are built on top. Keeping the smoke profiles out of the 60 and the demo resumes out of every eval set protects the Talent Head's blind labelling.
- Rejected: building the eval foundation first; running the skeleton on dev profiles (it would break blind labelling); showing real profiles in the demo (rule 6); PDF or DOCX input in the skeleton (it comes with the Phase 1 manifest check).

**ADR-008 · 2026-12-11 · After the walking skeleton: CPU speed plan, protected-word rows, prompt versioning**
- Decision 1 (speed): cut tokens now, choose the model after the dev eval.
  - `extract_v2` (prompt-change skill) drops education and certificates, caps item counts and keeps reasons short; it is measured against v1 on the same 10 resumes.
  - Extract leaves the scoring path only if match quality holds on the Phase 1 dev eval.
  - The product target becomes batch mode: 50 resumes overnight on the owner's laptop, with progress shown. 90 s per resume stays a reported stretch goal that doesn't block.
  - The README says plainly that the tool runs CPU-only.
- Decision 2 (sampler): from Phase 1, real profiles that mention protected attributes are kept as their own tagged group, with a leak rate reported separately. Profiles matching name patterns are still excluded. The labeller flags any leak instead of skipping it silently.
- Decision 3 (prompts): a prompt changes only as a new version file with a changelog. It is measured before and after on the demo and smoke sets (and on dev once it exists), and the Talent Head signs it off.
- Why:
  - The skeleton measured 260–270 s per resume for 9b and ~127 s for 4b, CPU only. Output length is a cost we can cut today; 9b vs 4b is a quality call that needs labels.
  - Redaction has to be proven on real messy text, not only on fixtures. An untagged mix would hide the leak rate in the averages.
- Rejected:
  - keeping 9b and only relaxing the target (it gives up a cheap gain);
  - switching to 4b on agreement alone (agreement between models is not accuracy);
  - keeping the protected-word filter (it hides the cases that matter most);
  - editing prompts in place.

**ADR-009 · 2026-12-12 · extract_v2 becomes the default; match_v2 waits for dev labels**
- Decision 1: `extract_v2` replaces `extract_v1` as the default extract prompt. `extract_v1` stays runnable through `--extract-prompt` so old run records can be reproduced. The measurement is in `eval/PROMPT_CHANGES.md`. Every prompt-change gate passed on qwen3.5:9b: shown quotes 100% verified, the raw quote rate held, 0 unparsed calls, 0 of 32 planted markers, and the injection twin identical. Extract got 22% faster (demo) and 55% faster (smoke).
- Conditions (Talent Head):
  - The 40/40 verdict agreement with v1 says nothing about extract quality, because match doesn't read extract output.
  - On smoke, raw quotes fell from 53 to 34 because fewer items came back. That is a coverage question, not a pass. From Phase 1, run-eval records count outputs that hit a cap (8 jobs, 15 skills, 5 projects), and the dev field spot check measures coverage.
- Decision 2: `match_v2` (shorter reasons) waits for the first Phase 1 dev eval. Match verdicts are exactly what the dev labels measure, and the batch target is already met (50 resumes × about 183 s is about 2.5 h).
- Rejected:
  - waiting for dev labels before switching extract (demo and smoke were the agreed bar for this change);
  - changing match before the merge (it could only be checked against v1 agreement).

**ADR-010 · 2026-12-12 · A first recruiter app before Phases 2–5 finish; no-build UI**
- Context: the owner had a hard deadline of about two hours and needed a usable, demonstrable product, not only a CLI.
- Decision 1: a Phase 6 slice ships early on `feat/recruiter-app`. It has a FastAPI app bound to 127.0.0.1 (`backend/shortlistlens/api/app.py`) and one static page (`api/static/`) with requisition, upload, shortlist, evidence view, override, dismiss, decision, audit log and CSV export.
- Decision 2: the UI is plain HTML/JS served by FastAPI, not Next.js, so there is no Node toolchain or npm install. The strict CSP allows only same-origin scripts, and the UI renders data with `textContent` only. Next.js stays the Phase 6 option if the UI outgrows one page.
- Decision 3: the store uses stdlib `sqlite3`, not SQLAlchemy, with a database in the local app-data folder (`SHORTLISTLENS_HOME` overrides it). It keeps only redacted text and the file type plus a short SHA-256 hash, never the file name, which often carries the candidate's name (fairness review); the browser sends only the extension; raw uploads and the IdentityRecord are not stored. The audit log is append-only.
- Decision 4: parse accepts DOCX (zip of XML, with macros, DOCTYPE/entity declarations and inflate bombs refused) and text-layer PDF through pypdf (encrypted files, image-only files and files over 20 pages refused). Parse and redact run at upload, so refusals show at once; the worker runs only the model stages.
- Not changed: Phases 2–5 keep their proof bars. The app shows today's pipeline (extract + match + code score); depth, checks and verification come later.
