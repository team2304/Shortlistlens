# Recruiting knowledge for ShortlistLens

How a senior recruiter reads a resume. Prompts, rubrics and reviewers draw on this file. Written from the Talent Head's practice; anything legal is marked "check this" and must be confirmed against the current source before it is quoted in the README or UI.

## 1. The 30-second scan
A recruiter reads in this order before deciding whether to read deeply:
1. **Current role and employer type** (product company, services, startup, research lab, freelance).
2. **Total experience and relevant experience.** Relevant = years doing the kind of work the requisition needs, not years since graduation.
3. **Last two roles:** titles, durations, and whether scope grew.
4. **Core stack** in the requisition's terms, and where each skill was *used* (job, project, coursework) versus only *listed*.
5. **Location and stated notice period** (shown as "stated, not confirmed").
6. **Anything that needs a question** (see section 4). It is a question, not a reason to stop reading.

The scan decides *how carefully to read next*, never the outcome. ShortlistLens shows the scan as a snapshot card and never scores it.

## 2. Reading verbs and numbers
**Ownership verbs** (strongest to weakest):
| Strength | Verbs | What it usually means |
|---|---|---|
| Owns | built, designed, led, owned, shipped, launched, architected, migrated | Personally responsible for the outcome |
| Contributes | implemented, developed, added, improved, optimised, maintained | Did real parts of the work inside someone else's design |
| Supports | assisted, helped, supported, participated, collaborated on | Was present; own part unclear: ask |
| Learned | studied, explored, familiar with, exposure to, basic knowledge of | Awareness, not delivery |

**Numbers:** a claim with a number and a baseline ("cut p95 latency from 800 ms to 120 ms") is evidence of measurement. A claim with a number but no baseline ("improved accuracy by 40%") needs a question. A claim with no number is a claim, not evidence. A claim with a link is the strongest.

**Skill lists:** "Expert in 25 technologies" means the list is a keyword list. Count only skills that appear in a job or project bullet; mark the rest "listed only" (neutral, not negative).

## 3. Project depth rubric
Score each project on six signals, then assign a level.

| Signal | Present when the resume says… |
|---|---|
| Problem | What real problem it solved and for whom (not "a todo app") |
| Constraint | A limit that shaped the design: data size, latency, cost, offline, privacy, scale |
| Trade-off | A choice between options and why ("chose SQLite over Postgres because…") |
| Result | A measured outcome: users, latency, accuracy, money, time saved |
| Link | A repo, live demo, paper or write-up |
| Ownership | Their own part is clear (owns/contributes verbs, team size, role) |

| Level | Name | Typical evidence |
|---|---|---|
| 0 | Tutorial clone | Follows a known tutorial or course template (todo, weather, Netflix clone, Titanic/MNIST/Iris notebooks, calculator, chat clone with no twist). Problem and constraint absent |
| 1 | Coursework / guided | Assigned or guided project; problem present, little constraint or trade-off; result usually a grade or demo |
| 2 | Real build | Own problem with at least one real constraint and one trade-off; working result; link likely |
| 3 | Production / at scale | Used by real users or in production; measured results; clear ownership; trade-offs under real constraints |

Rules: level comes from evidence in the text, quoted. A famous tutorial with a genuine extension (new data, new constraint, measured result) moves up a level. Never infer depth from the college or employer name.

## 4. Consistency checks: items to clarify
Each check is phrased as a question for the screening call, shows the lines it is based on, and names the common innocent explanations so nobody reads it as a verdict.

| Check | Innocent explanations to show with it |
|---|---|
| Two full-time roles overlap | Notice-period overlap, part-time or freelance work mislabelled, a contract role, a typo in dates |
| A full-time role starts before graduation | Internship converted to full-time, part-time degree, working student, degree completed late or distance mode |
| Copied project description (same text across candidates in a batch) | Shared team or college project, a common template from a placement cell |
| Same applicant appears twice | Applied through two channels, updated resume |
| Title much larger than described scope | Small company titles, title inflation outside the candidate's control |
| Expert-level claim with no use shown | Keyword list for applicant-tracking filters |

**Never raised as items:** career gaps (caregiving, health, study, layoffs, relocation; shown only as empty space on the timeline), job-change frequency, age, family status, college tier, location of birth.

## 5. What can be verified, and how
| Can be checked cheaply and legally (with the candidate's consent) | Needs consent plus a background-verification vendor (out of scope) |
|---|---|
| Public GitHub: repo exists, who owns it, commit authorship, fork vs original, languages, activity | Employment history with past employers |
| Certificate verify pages from issuers (Credly badges, Coursera verify links, Microsoft Learn credential links, NPTEL verify) | Degree verification with universities or national repositories |
| A portfolio or demo URL loads and matches the description | Criminal or court records |
| A LinkedIn PDF export the candidate uploads (compare titles and dates) | Reference checks |

Result words are only: **verified**, **could not verify** (with the reason), **not checked**. A failed lookup is never evidence against a person.

## 6. India specifics
- **Notice periods:** commonly 30 to 90 days for laterals; some companies buy out notice. Treat the stated notice period as "stated, not confirmed".
- **Campus vs lateral hiring:** campus hiring screens on projects, internships and fundamentals; lateral hiring screens on delivered work and scope. Different rubric weights, same evidence rules.
- **Offer behaviour:** dual offers and offer drops are common in lateral hiring; that is a process concern, never a screening signal.
- **AICTE / UGC:** recognition of institutions and programmes. ShortlistLens does not use college recognition or tier in any score (it is a prestige proxy).
- **DigiLocker / National Academic Depository:** official academic records, accessed only with the candidate's consent through proper channels; out of scope for this tool.
- **Digital Personal Data Protection Act, 2023 (DPDP):** personal data needs a lawful purpose and consent or a legitimate use, minimal collection, and erasure when no longer needed; the Rules phase in obligations over time. Check this: confirm current sections and dates before quoting.

## 7. Fair-hiring context (check this before quoting)
- **EU AI Act:** AI systems used for recruitment and selection are listed as high-risk.
- **New York City Local Law 144:** automated employment decision tools need a bias audit and candidate notice.
- **US EEOC:** adverse impact is commonly screened with the four-fifths (80%) rule on selection rates.

## 8. Wording guide: a flag is a question
| Never write | Write instead |
|---|---|
| fake / fraud / fraudulent / forged / liar / cheat / scam / blacklist | "could not verify", "item to clarify" |
| "Candidate lied about dates" | "Two full-time roles overlap Jan–Jun 2022 (lines 12, 18). Worth asking: was one part-time or a notice-period overlap?" |
| "Fake certificate" | "Could not verify the Coursera certificate: the verify page shows a different name. Ask the candidate for the correct link." |
| "Unqualified" | "Not shown: 3+ years of Python (no matching evidence found in the resume)" |
| "Job hopper" | (nothing; tenure is a neutral fact on the snapshot card) |
| "Gap in employment" | (nothing; the timeline shows it as empty space) |

Tone: neutral, specific, evidence-first, respectful to a person who is not in the room.
