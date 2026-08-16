# Sample End-to-End Run Log

Run `run_20260816_004829_aa4b44`, triggered on schedule, watchlist =
`Anthropic, OpenAI, Perplexity AI`. This is a real run of the actual code
in this repo (`DEMO_MODE=true`, so tool calls hit deterministic fixtures
instead of paid APIs — every other code path, including LangGraph
orchestration, retries, cost tracking, and the interrupt/resume
human-in-the-loop flow, is unmodified production logic). Annotations in
`> ` blockquotes explain what the agent is doing and why at each step.

---

```
2026-08-16 00:48:29,478 | run=run_20260816_004829_aa4b44 | INFO | marketpulse | === MarketPulse AI run started: run_id=run_20260816_004829_aa4b44 trigger=schedule watchlist=['Anthropic', 'OpenAI', 'Perplexity AI'] ===
```
> **Trigger fires.** GitHub Actions cron (`0 12 * * 1-5`) invoked `python -m src.run --trigger schedule`. A unique `run_id` is minted and a row is inserted into `runs` in SQLite before any work happens, so even a crash on the very first line is captured for the reliability report.

### 1. Planner — task decomposition

```
INFO | marketpulse.llm | DEMO_MODE call_llm node=planner model=gpt-4o
INFO | marketpulse.cost | llm_call node=planner model=gpt-4o prompt_tokens=86 completion_tokens=12 cost_usd=0.00034
INFO | marketpulse.nodes.planner | planner: competitor=Anthropic query='Anthropic product launch pricing funding news 2026'
... (repeated for OpenAI, Perplexity AI)
```
> **Reasoning step, not templating.** The planner doesn't just do `f"{competitor} news"` — it calls GPT-4o once per competitor to produce a *targeted* research angle (product launches, pricing, funding — not generic news), because a generic query returns noise. This is the "task decomposition" half of plan-and-execute: turning a flat watchlist into an explicit, ordered research plan (`state["plan"]`) before any tool runs.

### 2. Research — parallel tool use (fan-out)

```
INFO | marketpulse.tools.web_search | DEMO_MODE web_search query='Anthropic product launch pricing funding news 2026'
INFO | marketpulse.llm | DEMO_MODE call_llm node=research.summarize[Anthropic] model=gpt-4o-mini
INFO | marketpulse.cost | llm_call node=research.summarize[Anthropic] model=gpt-4o-mini prompt_tokens=193 completion_tokens=89 cost_usd=0.00008
INFO | marketpulse.tools.web_search | DEMO_MODE web_search query='Perplexity AI product launch pricing funding news 2026'
INFO | marketpulse.llm | DEMO_MODE call_llm node=research.summarize[Perplexity AI] model=gpt-4o-mini
INFO | marketpulse.tools.web_search | DEMO_MODE web_search query='OpenAI product launch pricing funding news 2026'
INFO | marketpulse.llm | DEMO_MODE call_llm node=research.summarize[OpenAI] model=gpt-4o-mini
```
> **Real concurrent agents, not a for-loop.** LangGraph's `Send` API dispatches one node per competitor (`research__Anthropic`, `research__OpenAI`, `research__Perplexity_AI`) that all execute in parallel branches of the same graph — note the interleaved timestamps (Anthropic → Perplexity → OpenAI, out of watchlist order) proving these aren't running sequentially. Each branch calls the `web_search` tool (function-calling schema in `tools/web_search.py`), then hands the raw results to **`gpt-4o-mini`** — the cheap model — for summarization into a short narrative + a list of checkable claims. This is the deliberate cost/quality split: high-volume, low-reasoning-depth work goes to the cheap model.

### 3. Verify — cross-source fact-checking guardrail

```
INFO | marketpulse.tools.scraper | DEMO_MODE fetch_page url='https://www.anthropic.com/news/claude-opus-4-6'
INFO | marketpulse.llm | DEMO_MODE call_llm node=verify.judge model=gpt-4o-mini
INFO | marketpulse.cost | llm_call node=verify.judge model=gpt-4o-mini prompt_tokens=144 completion_tokens=17 cost_usd=0.00003
... (repeated per claim x per candidate source, up to 3 sources/claim)
```
> **This is the guardrail, not a formality.** For every claim the research step extracted, `verify_claim()` independently re-fetches up to 3 candidate source pages (not just re-reading the search snippet) and asks a cheap-model judge, grounded strictly in the fetched page text, whether the page actually supports the claim. A claim only becomes `verified` with **2+ independent corroborating sources**; 1 source → `unverified` (reported but flagged); 0 → `contradicted` (excluded from headline findings). In this run, Anthropic's and OpenAI's claims each got 2 corroborating sources → verified; Perplexity AI had only 1 available source → flagged unverified in the final report (see `output/sample_report.md`).

### 4. Synthesize — final authoring (primary model)

```
INFO | marketpulse.llm | DEMO_MODE call_llm node=synthesize model=gpt-4o
INFO | marketpulse.cost | llm_call node=synthesize model=gpt-4o prompt_tokens=223 completion_tokens=71 cost_usd=0.00127
... (x3, one per competitor)
```
> **Reasoning quality matters here, so this step uses the primary model (`gpt-4o`), not the cheap one.** Each competitor's verified claims + summary are handed to GPT-4o with an explicit instruction: never state an `unverified`/`contradicted` claim as settled fact. The narrative text and the deterministic markdown renderer (`tools/report_writer.py` — no LLM involved, so formatting is 100% consistent) are combined into the final report and saved to `data/pending/run_20260816_004829_aa4b44.md`.

### 5. Human-in-the-loop checkpoint — the graph pauses

```
WARNING | marketpulse.tools.notifier | SLACK_WEBHOOK_URL not set — skipping Slack notification, logging instead:
:rotating_light: *MarketPulse AI — report awaiting approval*
Run `run_20260816_004829_aa4b44` covering: Anthropic, OpenAI, Perplexity AI
<...Approve & Send | Reject links...>
INFO | marketpulse | Run run_20260816_004829_aa4b44 is now AWAITING APPROVAL (paused at node(s): ('human_approval',)). Report saved to data/pending/run_20260816_004829_aa4b44.md. Approve with: python -m src.approve_run run_20260816_004829_aa4b44 --approve
```
> **The consequential action is gated on a human, by design.** Everything above ran fully autonomously. Delivery — the one action with an external, hard-to-undo effect — does not. `human_approval_node` calls LangGraph's `interrupt()`, which persists the entire graph state to the SQLite checkpointer and halts execution. The process then **exits**. Nothing is running in the background waiting; the run genuinely stops until a separate process resumes it. (In production this warning would instead be a real Slack message with clickable Approve/Reject links pointing at `webhook_server.py`.)

### 6. Resume — approval received, delivery executes

```
INFO | marketpulse | Resuming run_id=run_20260816_004829_aa4b44 with decision={'status': 'approved', 'comment': ''}
WARNING | marketpulse.tools.notifier | SMTP not configured — skipping email delivery for run_id=run_20260816_004829_aa4b44 (report saved to disk instead)
INFO | marketpulse.nodes.deliver | Report delivered for run_id=run_20260816_004829_aa4b44 via disk:data/pending/run_20260816_004829_aa4b44.md
INFO | marketpulse | Run run_20260816_004829_aa4b44 resumed and finished with status=success
```
> Roughly 1.2 seconds later (in this demo — could be hours/days in production), a separate invocation of `python -m src.approve_run run_20260816_004829_aa4b44 --approve` loaded the checkpointed state from SQLite by `thread_id=run_id` and resumed the graph with `Command(resume={"status": "approved"})`. Only now does `deliver_node` run and the report actually goes out. The run is marked `success` in the `runs` table with full cost/timing already recorded from steps 1-4.

---

**Total for this run:** 18 LLM calls, $0.00520, ~1.27s of node execution time (excluding the human wait between pause and resume, which is deliberately unbounded).
