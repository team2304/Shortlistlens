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
