# ShortlistLens: architecture (pipeline contract)

Read this before building or changing any pipeline stage. If a stage's contract changes, update this file in the same commit (the `pipeline-step` skill says how). Schema names are the Pydantic models that will live in `backend/shortlistlens/schemas.py`; they are defined when each stage is built.

## Stages

```mermaid
flowchart LR
    A[Upload PDF/DOCX] --> B[parse]
    B --> C[redact]
    C -->|redacted text only| D[extract]
    D --> E[match: RAG over chunks]
    R[Requisition] --> E
    D --> F[depth]
    D --> G[checks: items to clarify]
    E --> H[score]
    F --> H
    H --> I[Shortlist + evidence]
    G --> I
    C -.identity record.-> V[verify agent: consent-gated]
    V -.verified / could not verify / not checked.-> I
    I --> J[Recruiter review: override / dismiss]
    J --> K[(Audit log)]
```

| Stage | Input | Output | Model | Failure behaviour |
|---|---|---|---|---|
| parse | uploaded file bytes | `ParsedDocument` (text, file hash; page/line map with PDF/DOCX in Phase 1) | none | UTF-8 text (200 KB cap), DOCX (zip of XML; macros, DOCTYPE/entities and inflate bombs refused) and text-layer PDF via pypdf (encrypted, image-only, >20 pages refused); 5 MB upload cap; never executed (ADR-010) |
| redact | `ParsedDocument` | `RedactedDocument` (every removal is one `[REDACTED]` token, so the token doesn't reveal the category; per-category counts kept) + `IdentityRecord` (kept apart) | rules (skeleton); spaCy NER (Phase 2) | If redaction is unsure, it redacts. Tests check the actual Ollama payloads, not only `redact()` output |
| extract | `RedactedDocument` | `Profile` (experience timeline with dates, skills with where used, projects, certificates, education), every field with a verbatim quote | qwen3.5:9b, JSON schema | Invalid JSON: one retry, then the field is `unparsed`, never guessed. Quotes that fail `quote_in_source()` drop the field |
| match | `RedactedDocument` (skeleton: whole text; later: `Profile` chunks) + requirement id, text, kind, min_years (never weights) | `RequirementVerdict[]` (Met / Partial / Not shown / unparsed + quote + character span) | skeleton: qwen3.5:9b, one call for all requirements; later: BM25 + embeddings retrieve top-k chunks first | One verdict per id: missing ids are unparsed ("not judged"), unknown and duplicate ids are dropped and counted. A Met/Partial quote that fails `quote_in_source()` or comes from a line that reads like an instruction becomes "Not shown" |
| depth | `Profile.projects` | `ProjectDepth[]` (six signals, level 0–3, reason, quotes) | qwen3.5:9b with the rubric in docs/RECRUITING.md | Unverified quote → signal absent |
| checks | `Profile` (+ batch for duplicates and copied text) | `ClarifyItem[]` (question, evidence lines, innocent explanations) | code only | Never raises gaps, tenure or anything in RECRUITING.md §4 "never raised" |
| score | verdicts + requisition weights | `FitScore` (Met 1, Partial 0.5, otherwise 0, over the full weight, 0–100; breakdown; unjudged and unverified lists) | code only | Unjudged requirements mark the score incomplete ("incomplete: N of M not judged"). Depth, checks and verification are shown beside the score, not inside it |
| verify (Phase 5) | `IdentityRecord` links + consent flag | `Verification[]` (verified / could not verify / not checked + reason) | agent choosing tools: GitHub public API, allowlisted verify pages | No consent → not checked. Off-allowlist, redirect off-list, timeout → could not verify |
| review | everything above | overrides, dismissals | human | Every change is written to the audit log |

## Identity boundary
- Only `redact` sees the raw text. Everything on the scoring path (extract, match, depth, checks, score) reads `RedactedDocument` and never imports the identity store.
- Only `verify` reads `IdentityRecord`, and only after consent.
- The recruiter's screen may join identity back for display; scoring code may not. A test enforces the import boundary.

## Folder map
```
backend/shortlistlens/
  api/            app.py: FastAPI recruiter app bound to 127.0.0.1; static/: one-page UI (ADR-010)
  pipeline/       parse.py redact.py extract.py match.py depth.py checks.py score.py verify/ (Phase 5)
  prompts/        versioned prompt files (extract_v1.md …); change only via the prompt-change skill
  schemas.py      Pydantic models named in the table above
  store.py        stdlib sqlite3 in local app-data: requisitions, candidates (redacted text only), append-only audit log
  llm.py          Ollama client: JSON-schema output, thinking off, retries, run log
  evidence.py     quote_in_source(), spans, quote classes, instruction-like lines
  screen.py       one resume end to end (at most 3 LLM calls)
  cli.py          walking-skeleton CLI: screen, demo, compare
eval/  datasets/ (dev/, test/)  labels/ (dev/, test/)  runs/  RESULTS.md
data/  synthetic/  external/ (gitignored: <id>/raw never read, <id>/sample, <id>/derived)  private/ (gitignored, blocked)
scripts/  checks/  smoke_ollama.py
web/  (Next.js, only if the one-page UI is outgrown; ADR-010)
```

## What may leave the machine
| Data | Leaves the machine? |
|---|---|
| Uploaded resumes, their profiles and verdicts, requisition text (product use) | Never. Local Ollama only. |
| Approved public dataset files | Downloaded only: an HTTPS GET of a pinned file. Nothing is uploaded. |
| The evaluation sample of an approved dataset | Read by the LLM labelling reviewer (hosted API) for labelling and dev error analysis only. The product processes it with local models only. |
| Synthetic data; real-track labels (ids, verdicts, spans); metrics | Committed to the repo |
| GitHub username or repo URL found in a consented resume | Yes, to `api.github.com` only, in Phase 5 |
| Certificate verify URL found in a consented resume | Yes, to allowlisted issuer domains only, in Phase 5 |
| Anything in tests | Never: verification tests use recorded HTTP fixtures |
