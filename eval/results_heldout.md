# Verification eval results -- heldout set

Run against the REAL `verify_claim` pipeline (live fetch_page + real LLM judge, `22` total source fetches across `20` labeled claims). Not demo mode, not simulated.

**Overall accuracy: 20/20 (100.0%)**

With only 20 labeled examples, a bare percentage overstates precision -- 95% Wilson confidence interval on overall accuracy: **83.9% - 100.0%**.


## Per-class precision / recall / F1

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| verified | 1.00 | 1.00 | 1.00 | 2 |
| unverified | 1.00 | 1.00 | 1.00 | 9 |
| contradicted | 1.00 | 1.00 | 1.00 | 9 |

## Confusion matrix (rows = expected, cols = actual)

| expected \\ actual | verified | unverified | contradicted |
|---|---|---|---|
| verified | 2 | 0 | 0 |
| unverified | 0 | 9 | 0 |
| contradicted | 0 | 0 | 9 |

## Misses (0 of 20) -- reported even though they make the number look worse

None -- every labeled claim landed on its expected status.
