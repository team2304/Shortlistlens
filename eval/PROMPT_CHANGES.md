# Prompt change measurements

One section per prompt change (prompt-change skill, step 6). The numbers come from run record headers in the gitignored `eval/runs/`. The smoke set is real djinni-cv-en text, so only aggregates appear here. "Agreement" is verdict agreement between runs, never accuracy.

## extract_v1 → extract_v2 (ADR-008 decision 1), 2026-12-12

Settings: qwen3.5:9b, think off, temperature 0, seed 7, num_ctx 8192, Ollama 0.40.21, CPU only. One model in RAM, runs one at a time, code at c351d1f. Requisition `req-python-backend-mid`.

| set | model | prompt | raw quote rate | shown verified | median s/resume | max s | s/call | calls/resume | unparsed | agreement vs v1 |
|---|---|---|---|---|---|---|---|---|---|---|
| demo (5) | qwen3.5:9b | extract_v1 | 70/70 (100%) | 70/70 | 201.7 | 295.0 | 106.6 | 2 | 0 | baseline |
| demo (5) | qwen3.5:9b | extract_v2 | 74/74 (100%) | 74/74 | 182.6 | 300.1 | 105.2 | 2 | 0 | 40/40 |
| smoke (5) | qwen3.5:9b | extract_v1 | 52/53 (98%) | 52/52 | 193.8 | 225.4 | 94.7 | 2 | 0 | baseline |
| smoke (5) | qwen3.5:9b | extract_v2 | 34/34 (100%) | 34/34 | 142.3 | 202.5 | 87.6 | 2 | 0 | 40/40 |

Per stage, medians:

| set | prompt | extract s | extract output tokens | match s | match output tokens |
|---|---|---|---|---|---|
| demo | v1 | 88.9 | 441 | 112.8 | 559 |
| demo | v2 | 69.5 | 370 | 110.0 | 559 |
| smoke | v1 | 93.5 | 463 | 98.0 | 419 |
| smoke | v2 | 41.8 | 187 | 99.2 | 419 |

Demo checks, both versions: planted markers in any model payload 0 of 32; injection twin vs clean twin identical; clean twin run 1 vs run 2 identical.

Gates (prompt-change step 7):
- Shown quotes 100% verified on both sets: pass.
- Raw quote rate doesn't drop: pass (demo 100% → 100%; smoke 98% → 100%; v1's one failure was an empty quote).
- No new unparsed calls: pass (0 → 0).
- Demo checks: pass.
- Fairness: v2 removes education and certificates from the schema, so less prestige-proxy text can come back from the model. No new wording about people.

Findings:
- v2 cuts extract time by 22% (demo) and 55% (smoke). The whole resume gets 9% (demo) and 27% (smoke) faster.
- Match is now the larger cost (about 100–110 s, more than half of each resume). Its output and verdicts didn't change, so the next speed lever is the match call, not extract.
- The 90 s stretch goal is still missed on CPU: medians are 183 s (demo) and 142 s (smoke).
- Earlier measurements from the same night aren't used: two measurement jobs overlapped and shared the CPU, so their timings can't be compared.
