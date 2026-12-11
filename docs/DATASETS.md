# ShortlistLens: approved datasets (register)

The register an auditor reads. Everyone reads it before touching real data. Policy: ADR-006 in `docs/DECISIONS.md`. Each entry was checked on its own pages on 2026-12-11. Re-pinning a dataset is a Talent Head decision, recorded here.

## Approval rules
A dataset is approved only if all of these hold:
1. It is public, and its licence allows our use.
2. It was not scraped against a site's terms.
3. Contact details are removed or absent.
4. It is not gated, or the owner accepted the terms.
5. It has a pinned revision (a commit hash, never `main`) and a SHA-256, and its allowed uses are written down.

## Handling (all datasets)
- Storage: `data/external/<id>/raw/` holds only the downloaded file; `sample/{dev,test}/` holds rendered texts; `derived/` (Phase 3) holds real text under a synthetic header or with a planted injection. All gitignored; `*.parquet` is ignored everywhere.
- Fetch: `uv run python -I scripts/data/fetch_external.py <id>`. Pinned HTTPS GET, redirects only to Hugging Face hosts, size cap, SHA-256 checked before parsing, generic User-Agent, no token.
- The labelling reviewer may read `sample/dev` and dev `derived/`; `sample/test` only when the talent-head labels it; never `raw/` or `data/private/`; never a web search about anything in a profile.
- Upstream changes: before the Phase 7 test run, check whether the upstream revision has moved.

---

## djinni-cv-en
- **Status:** APPROVED (Phase 1)
- **Source pages:** [card](https://huggingface.co/datasets/lang-uk/recruitment-dataset-candidate-profiles-english) and [paper](https://aclanthology.org/2024.unlp-1.2).
- **Licence:** [MIT](https://opensource.org/license/mit). It is in the card metadata, and the paper's abstract says the data is "accessible under the MIT license".
- **Collection and consent:** Djinni, a Ukrainian IT job platform, shared its 2020–2023 data with the authors. The paper says the platform has "a strict policy requiring registration through anonymized profiles only", and that contributors can ask for their data to be deleted. The paper does not say candidates consented to the research release.
- **Personal details:** CVs that contained phone numbers, emails, addresses or social links were dropped (under 0.2% of CVs). Names were not removed: the paper's Table 3 counts name mentions in about 3.85% of English CVs. A small share mention gender, age or religion (paper §4); [a later paper](https://arxiv.org/html/2508.21179v1) also lists marital and military status.
- **Checked at fetch (2026-12-11, sampler filter v1, aggregates only):**
  - 210,250 rows; SHA-256 matched the pin. Columns: Position, Moreinfo, Looking For, Highlights, Primary Keyword, English Level, Experience Years, CV, CV_lang, id.
  - Primary Keyword has 41 values, plus 43 rows without one. The largest groups are JavaScript (33,980), QA (25,089), Design (15,068), Project Manager (12,499) and Java (11,463); Python has 7,588.
  - Our filter excluded:
    - 4,766 rows (2.3%) on name patterns. That is fewer than the paper's 3.85%, so the regex misses some names, and the labeller still skips any that remain.
    - 6,514 rows (3.1%) on protected-attribute words.
    - 33,855 rows (16.1%) on contact patterns. This is far above the paper's "under 0.2%" because our filter also counts any URL, phone-like run and the words github, linkedin, telegram, skype, whatsapp and viber.
    - 4,078 rows on length (outside 300–6,000 rendered characters).
  - 161,037 rows are eligible.
- **Smoke split (ADR-007):** `eval/datasets/real/djinni-cv-en.smoke.json`, seed 20261211.
  - It holds 5 ids (3 with Python as the primary keyword, 2 with others), reserved from eval. The Phase 1 sampler must exclude them.
  - Rendered length is 758–3,016 characters (median 1,433).
- **Size, language and region:** 210,250 English profiles from the Ukrainian IT market. CV text is short: the median is about 750 characters ([column statistics](https://datasets-server.huggingface.co/statistics?dataset=lang-uk/recruitment-dataset-candidate-profiles-english&config=default&split=train), read without opening any row).
- **Labels:** no hiring outcomes (the paper lists "Unlabelled data" as a limitation). There are self-reported experience years (0–11), a role keyword (41 values) and English level.
- **Gated:** no (the API reports `gated: false`).
- **Pin:**
  - revision `86255174c6c378a2b52cd7e81d79002c64d899a6`
  - file `data/train-00000-of-00001.parquet`
  - size 237,415,736 bytes
  - SHA-256 `a7b1378e0b231507c377659bf2c80fa4ba60c4e31e1107b13425d103879ecc3b`
- **Our allowed uses:** the real track (R): 60 profiles, filtered and stratified, seed 20261211, dev 40 / test 20; labelling by the talent-head (AI); error analysis on dev; fairness swaps and injection copies under a synthetic header, kept local; spot check of field accuracy on 20 dev profiles; a 5-profile smoke set for the walking skeleton (ADR-007), disjoint from the 60, never labelled, never in eval.
- **Never-uses:** committed text, screenshots or demo; re-identification attempts; web searches about a profile; model training.
- **Rendered fields:** position, "Experience: N years (self-reported)", highlights, CV text, more info.
- **Excluded fields:** English level (a proxy); "Looking For" (preferences, possibly salary); role keyword (used for sampling only).
- **Attribution:** Drushchak, N. and Romanyshyn, M. (2024). Introducing the Djinni Recruitment Dataset: A Corpus of Anonymized CVs and Job Postings. UNLP @ LREC-COLING 2024, pp. 8–13.
- **Known limits:** short texts (not multi-page resumes); Ukrainian IT market only; self-reported experience years and role keyword are not ground truth; no demographics; some profiles mention names or protected attributes, so the sampler filters and the labeller skips any that remain.

## djinni-jd-en
- **Status:** APPROVED (Phase 1)
- **Source pages:** [card](https://huggingface.co/datasets/lang-uk/recruitment-dataset-job-descriptions-english) and [paper](https://aclanthology.org/2024.unlp-1.2).
- **Licence:** MIT.
- **Collection and consent:** the same Djinni release as `djinni-cv-en`. Job ads are written to be public by the employers who post them.
- **Personal details:** checked at fetch (2026-12-12, aggregates only). Of the 30,412 ads in our 3 families (Python, JavaScript, QA), the filter dropped 3,712 (12.2%) for contact details, URLs or handles and 72 for recruiter-name patterns. The ad renderer masks the company name as `[COMPANY]`. It masks only the exact company-name field: brand or client names inside the title or body can remain (seen in 2 of the 15 sampled ads). Nothing from ad text is committed, and requisitions are written in our own words. It doesn't apply the protected-word filter, because ads describe roles, not people. Job ads can carry recruiter names, emails, phone numbers and links, so the sampler applies the same contact, URL and handle filter as for CVs. the development tooling reads ads only from the filtered sample in `data/external/djinni-jd-en/sample/` (hard rule 1), never from the full dump; the company name is dropped from our requisitions.
- **Size, language and region:** 141,897 English job ads from the Ukrainian IT market; the median description is about 1,630 characters. Fields include company name, experience band (no_exp to 5y), role keyword and English level.
- **Labels:** none for our purpose.
- **Gated:** no.
- **Pin:**
  - revision `b56a6054c10f1266a141e37c8df66c79ff2863af`
  - file `data/train-00000-of-00001.parquet`
  - size 145,859,589 bytes
  - SHA-256 `71dddaf0d9660f34ddf946953b67f54f1e7d60e22dcf9a4b8139b6378b18aab9`
- **Our allowed uses:** the Talent Head picks 3 ads and rewrites each as our own structured requisition (`eval/requisitions/`), used by both tracks. Our requisitions may appear in the repo and README without company names and without copied sentences.
- **Never-uses:** committing ad text; showing ads with company names; model training.
- **Rendered and excluded fields:** the ad text is read to write requisitions; company name is excluded from anything we keep.
- **Attribution:** as for `djinni-cv-en`.
- **Known limits:** Ukrainian IT market; wording and must-haves reflect that market.

## jobhop
- **Status:** APPROVED for Phase 4 (optional; aggregate numbers only)
- **Source page:** [card](https://huggingface.co/datasets/aida-ugent/JobHop).
- **Licence:** CC BY 4.0.
- **Collection and consent:** pseudonymised resumes of registered jobseekers from VDAB, the Flemish public employment service, under a research agreement. Consent is not stated.
- **Personal details:** there is no free text, only occupation codes (ESCO), quarter-level dates and education level. The card itself says the data is "strongly pseudonymized rather than fully anonymous".
- **Size, language and region:** version 2 holds 355,315 career timelines; Flemish labour market.
- **Labels:** none.
- **Gated:** no.
- **Pin:** revision `766921f12b66eb886841393ab0400321e0373cb4`. The file, size and SHA-256 are recorded at the first fetch and confirmed by the Talent Head.
- **Our allowed uses:** base rates of overlapping roles in real careers, to calibrate the Phase 4 checks; early starts before graduation, if education dates exist (to be checked).
- **Never-uses:** reading rows (the labelling reviewer never does; scripts print aggregates only); re-identification; inferring protected attributes; any basis for decisions about individuals.
- **Rendered and excluded fields:** nothing is rendered into text; aggregates only.
- **Attribution:** as required by CC BY 4.0, from the card.
- **Known limits:** no free text; a different market from the one we screen for; pseudonymised, not anonymous.

## talentclef-2026-a-en
- **Status:** CONDITIONAL (Phase 3 stretch). No fetch and no read until every approval rule in this file is met and the Talent Head sets this entry to APPROVED; a confirmed licence alone is not enough.
- **Source pages:** [corpus description](https://talentclef.github.io/talentclef/docs/talentclef-2026/data/description_corpus) and [datasets page](https://talentclef.github.io/talentclef/docs/talentclef-2026/data/datasets).
- **Licence:** not confirmed. The site footer reads "CC BY 4.0 | All Rights Reserved", and the Zenodo record (doi 10.5281/zenodo.17625261) did not respond from this network. Use it only after the Zenodo record shows an open licence.
- **Collection and consent:** synthetic résumés and job ads "generated from structured data derived from real job descriptions and curricula vitae".
- **Personal details:** to be checked when fetched.
- **Size, language and region:** a development set of 10 job queries with 472 résumés per language (English and Spanish).
- **Labels:** human experts labelled each pair as suitable or not (1/0). It is the only human-labelled ranking set found.
- **Gated:** to be checked.
- **Pin:** none yet.
- **Our allowed uses:** a human-label ranking check, once this entry is APPROVED.
- **Never-uses:** anything before this entry is APPROVED; its human labels as fairness ground truth.
- **Rendered and excluded fields:** to be decided at approval.
- **Attribution:** to be taken from the Zenodo record.
- **Known limits:** generated text, not real resumes; licence pending.

## Rejected
- **Kaggle "Resume Dataset" (snehaanbhawal):** listed as "CC0: Public Domain", but its own description says it was "scrapping individual resume examples from www.livecareer.com". An uploader can't waive rights to content that isn't theirs, and nobody consented. [Kaggle metadata](https://www.kaggle.com/api/v1/datasets/view/snehaanbhawal/resume-dataset)
- **ResumeAtlas (MIT tag):** sources are not named ("diverse sources"), and the preview shows names, phone numbers, emails and street addresses. [card](https://huggingface.co/datasets/ahmedheakl/resume-atlas), [abstract](https://arxiv.org/abs/2406.18125)
- **DataTurks "Resume Entities for NER":** licence "Unknown"; indeed.com resumes annotated for name and email. [Kaggle metadata](https://www.kaggle.com/api/v1/datasets/view/dataturks/resume-entities-for-ner)
- **cnamuangtoun/resume-job-description-fit:** no licence tag, and no stated origin for the resumes, job ads or fit labels. [HF API](https://huggingface.co/api/datasets/cnamuangtoun/resume-job-description-fit)
- **netsol/resume-score-details:** job ads and scores were "generated and assessed using GPT-4o", so there are no human labels. The licence says only "cc", and the example record has a name and email. [card](https://huggingface.co/datasets/netsol/resume-score-details)
- **LinkedIn Job Postings 2023–24 (Kaggle):** claims "CC BY-SA 4.0", but the postings were scraped, and LinkedIn scraping is already on our won't-do list. [Kaggle metadata](https://www.kaggle.com/api/v1/datasets/view/arshkon/linkedin-job-postings)
- **lukebarousse/data_jobs (Apache-2.0 tag):** collected by a bot scraping Google job results; the uploader's licence can't cover employers' text. [HF API](https://huggingface.co/api/datasets/lukebarousse/data_jobs)
- **SkillSpan (CC BY 4.0):** clean and human-annotated, but it measures skill extraction from job ads, which we don't do (requirements come from the recruiter's intake). Parked, not rejected on quality. [HF API](https://huggingface.co/api/datasets/jjzha/skillspan)
