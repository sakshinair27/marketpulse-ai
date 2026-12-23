# Verification eval results -- dev set

Run against the REAL `verify_claim` pipeline (live fetch_page + real LLM judge, `13` total source fetches across `12` labeled claims). Not demo mode, not simulated.

**Overall accuracy: 11/12 (91.7%)**

With only 12 labeled examples, a bare percentage overstates precision -- 95% Wilson confidence interval on overall accuracy: **64.6% - 98.5%**.


## Per-class precision / recall / F1

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| verified | 0.00 | 0.00 | 0.00 | 1 |
| unverified | 0.83 | 1.00 | 0.91 | 5 |
| contradicted | 1.00 | 1.00 | 1.00 | 6 |

## Confusion matrix (rows = expected, cols = actual)

| expected \\ actual | verified | unverified | contradicted |
|---|---|---|---|
| verified | 0 | 1 | 0 |
| unverified | 0 | 5 | 0 |
| contradicted | 0 | 0 | 6 |

## Misses (1 of 12) -- reported even though they make the number look worse

| id | company | claim | expected | actual | confidence |
|---|---|---|---|---|---|
| D12 | Anthropic | Claude 3 Opus is one of the models in Anthropic's Claude 3 f... | verified | unverified | 0.50 |
