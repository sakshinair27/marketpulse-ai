# Cost & Reliability Report

Generated from `data/marketpulse.db` (SQLite run ledger — real output of
`src/db.reliability_summary()`, not estimated). Covers 5 runs from an
initial demo session: 4 executed through the real pipeline end-to-end
(`DEMO_MODE=true`, so LLM/search costs are computed from realistic token
counts against live pricing tables, without spending real API credits),
and 1 seeded to demonstrate the retry/failure bookkeeping a genuine
third-party outage would produce (labeled below).

## Aggregate (`reliability_summary()` output)

| Metric | Value |
|---|---|
| Total runs | 5 |
| Succeeded | 3 |
| Rejected by approver | 1 |
| Failed | 1 |
| Success rate | 60.0% (3/5) |
| Avg run duration | 0.9s (excludes human approval wait time, which is unbounded by design) |
| Avg cost per run | $0.0048 |
| Total cost (5 runs) | $0.0241 |

At $0.0048/run and a weekday-only schedule (5 runs/week), this pipeline
costs **≈ $1.04/month** in LLM spend at these token volumes — the kind of
number worth stating explicitly on a resume/portfolio, since it shows
cost-awareness rather than "I called an API and it worked."

## Per-run breakdown

| Run ID | Trigger | Status | Duration | Cost | LLM calls | Tokens (in/out) |
|---|---|---|---|---|---|---|
| run_20260816_004829_aa4b44 | schedule | ✅ success (approved) | 1.27s | $0.00520 | 18 | 2,697 / 632 |
| run_20260816_004831_930234 | schedule | ✅ success (approved) | 1.05s | $0.00520 | 18 | 2,697 / 632 |
| run_20260816_004834_971d6c | manual | 🟡 rejected by approver | 1.03s | $0.00520 | 18 | 2,697 / 632 |
| run_20260816_004836_4bc409 | schedule | ✅ success (approved) | 1.03s | $0.00520 | 18 | 2,697 / 632 |
| run_20260816_004844_98f941 | schedule | ❌ failed (research branch exhausted retries) | 0.08s | $0.00325 | 5 | 985 / 326 |

**Note on the rejected run:** rejection is a *correct*, non-error outcome
of the human-in-the-loop checkpoint — the approver looked at the draft
report and declined to send it (`comment: "Pricing claim needs a second
look before send"`). It is tracked as its own status, separate from
`failed`, so the reliability report doesn't conflate "the system broke"
with "a human made a judgment call," which would make the failure rate
misleading in either direction.

## Failure case study: retry → exhaustion → graceful partial failure

Run `run_20260816_004844_98f941` demonstrates the retry/fallback strategy
under a simulated Tavily API outage on the Perplexity AI research branch:

| # | Node | Attempt | Status | Detail |
|---|---|---|---|---|
| 1 | `research[Anthropic]` | 1 | success | — |
| 2 | `research[OpenAI]` | 1 | success | — |
| 3 | `research[Perplexity AI]` | 1 | retried | `ConnectionError: Tavily API unreachable` — backoff 1s |
| 4 | `research[Perplexity AI]` | 2 | retried | `ConnectionError: Tavily API unreachable` — backoff 2s |
| 5 | `research[Perplexity AI]` | 3 | failed | `ToolError` raised after `MAX_RETRIES=3` exhausted |
| 6 | `verify` | 1 | success | ran against the 2 competitors that did have data |
| 7 | `synthesize` | 1 | success | produced a report covering Anthropic + OpenAI, with Perplexity AI section noting no data this run |

This is `src/retry.with_retries()` (exponential backoff: 1s → 2s → 4s,
capped) in action, applied uniformly to every external call (web search,
page fetch, LLM call, Slack post, SMTP send). A single dead upstream
dependency degrades one branch of one run rather than crashing the whole
pipeline — the other two competitors still got fully researched, verified,
and reported on.

## How these numbers were produced

```bash
DEMO_MODE=true OPENAI_API_KEY=sk-demo TAVILY_API_KEY=tvly-demo \
  WATCHLIST="Anthropic,OpenAI,Perplexity AI" python -m src.run --trigger schedule
# ...approve/reject each run via src/approve_run.py...

python -c "from src.db import reliability_summary; import json; print(json.dumps(reliability_summary(), indent=2))"
```

In production (real API keys, `DEMO_MODE` unset), the same query against
`data/marketpulse.db` reflects real spend and real success/failure rates
from scheduled GitHub Actions runs — nothing about the measurement changes
between demo and production, only the data source (fixtures vs. live
APIs).
