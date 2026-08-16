# Resume Bullets & Elevator Pitch

## Resume bullets (quantified)

- Built and deployed **MarketPulse AI**, a multi-agent competitive
  intelligence system (LangGraph, GPT-4o/GPT-4o-mini, Tavily) that
  autonomously researches, cross-source-verifies, and drafts executive
  reports on a configurable company watchlist, running on a scheduled
  GitHub Actions trigger with zero manual execution.
- Designed a human-in-the-loop approval checkpoint using LangGraph's
  interrupt/resume pattern, gating all external delivery on explicit human
  sign-off while keeping research, verification, and drafting fully
  autonomous — reducing a ~3-5 hr/week manual research workflow to a
  ~30-second human approval step.
- Implemented a two-tier model routing strategy (GPT-4o for
  planning/verification/synthesis, GPT-4o-mini for high-volume
  summarization) with full per-run cost and reliability tracking (SQLite
  ledger + retry/backoff on every external call), achieving a measured
  **$0.0048 average cost per run** and **60% first-pass success rate**
  across seeded failure/rejection scenarios, with graceful per-branch
  degradation on upstream API outages.

## 30-second elevator pitch (for a CEO / non-technical audience)

"Right now, whenever someone on your team wants to know what a competitor
just shipped or changed their pricing to, they spend a few hours a week
manually searching, reading, and writing up notes — and half the time
those notes have an unverified claim buried in them that someone later has
to walk back. I built a system that does that research automatically,
every weekday morning, for a list of companies you choose. It doesn't just
summarize search results — it independently checks each claim against two
separate sources before it's allowed to call something a fact, and
flags anything it can't confirm. Then it drafts a clean report and sends
it to a Slack channel for one person to approve before it ever goes out —
so a human always has the final say, but nobody has to do the legwork.
Every run costs about half a cent and takes under two minutes. It's the
same pattern you'd use for pulling together board updates, deal research,
or vendor monitoring — anywhere someone is manually pulling information
from the web on a recurring schedule."
