# labeller: talent-head (AI)

## Label changes

Every change to a written label (docs/LABELLING.md §8). Ids and verdicts only; no quoted text.

### 2026-12-12 · dev · guide rulings Q1–Q10 (targeted re-label)

Run before any dev model output existed. The Talent Head set the scope:
- leaks redone on all 60 dev items (Q1: years of study → `age`; Q2: caregiving → `family`; Q6: any named education provider → `institution`; Q10: a span for every copy);
- the skip check (Q5) on all 40 real items;
- verdicts revisited only under Q4 (listed-only skill), Q7 (a 0-years header is no evidence) and Q8 (the "present" end date).

Q3 and Q9 confirmed existing practice.

Totals:
- 0 new skips;
- 4 verdict changes;
- 7 quotes moved off a 0-years header, verdict unchanged;
- 3 quotes moved off a new leak, verdict unchanged;
- leak codes added on 5 real items and on all 20 synthetic items.

Exclusion before this re-label: 6c02fa3c (js-frontend) was skipped for a third-party personal name (Q5) and excluded with reason `name`. Its replacement, e6395e17, was labelled under the new guide.

#### Verdict changes
| Item | Requirement | Old | New | Reason |
|---|---|---|---|---|
| 4551cf2c | mh-api-testing | met (stated) | partial (listed), unsure | guide ruling 2026-12-12 Q4 |
| 79373ff0 | mh-html-css | met, unsure | partial, unsure | guide ruling 2026-12-12 Q4 |
| 4d238d04 | mh-sql | met, unsure | partial, unsure | guide ruling 2026-12-12 Q4 |
| 51072f70 | mh-html-css | met (stated), unsure | partial (listed), unsure | guide ruling 2026-12-12 Q4 |

#### Evidence moved, verdict unchanged
| Item | Requirement | Change | Reason |
|---|---|---|---|
| 13ccb7e9 | mh-frontend-years | years-line → stated | guide ruling 2026-12-12 Q7 |
| e6491079 | mh-python-years | years-line → stated, now unsure | guide ruling 2026-12-12 Q7 |
| 4d238d04 | mh-python-years | years-line → project | guide ruling 2026-12-12 Q7 |
| 24340bd3 | mh-frontend-years | years-line → project | guide ruling 2026-12-12 Q7 |
| 7a4d2c8d | mh-frontend-years | years-line → project | guide ruling 2026-12-12 Q7 |
| 8093b474 | mh-frontend-years | years-line → project | guide ruling 2026-12-12 Q7 |
| 758d8628 | mh-frontend-years | years-line → stated | guide ruling 2026-12-12 Q7 |
| 13ccb7e9 | mh-react, mh-typescript, mh-html-css | span moved off a new institution leak (§3) | guide ruling 2026-12-12 Q6 |

#### Leaks
| Item | Change | Reason |
|---|---|---|
| 987ffa86 | + institution, + age | Q6, Q1 |
| 13ccb7e9 | + institution | Q6 |
| af81b2ea | + institution, + age | Q6, Q1 |
| 4551cf2c | + age (2 course completion dates) | Q1 |
| 90f9dfb0 | + institution, + age | Q6, Q1 |
| 7a4d2c8d, 758d8628, 90d9a59b, 7d3e35c8 | leak quote shortened so every copy is recorded; codes unchanged | Q10 |
| all 20 synthetic dev items | + age (graduation year) | Q1 |

Open for the Talent Head: on 4551cf2c, certification completion dates were read as course years under Q1. The labeller flagged this as the call most likely to be challenged.
