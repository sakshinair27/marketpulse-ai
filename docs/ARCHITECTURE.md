# Architecture — MarketPulse AI

## What it automates

A recurring, multi-step business workflow: **competitive intelligence
gathering, verification, and reporting**. Every weekday morning, without a
human initiating it, the system researches a configurable watchlist of
competitors, cross-verifies every factual claim against independent
sources, drafts a structured executive report, and holds it for one human
approval before it goes out. This is the job a junior analyst spends 3-5
hours/week on manually; here it runs unattended in under two minutes of
compute, with a human spending ~30 seconds approving the output.

## Diagram (described)

```
┌──────────────┐     ┌──────────────┐
│ GitHub Actions│     │  FastAPI     │
│ cron (weekday)│     │  /trigger    │   <- event trigger alternative
│  OR           │     │  webhook     │
│ workflow_     │     └──────┬───────┘
│ dispatch      │            │
└──────┬────────┘            │
       └──────────┬──────────┘
                   ▼
         ┌───────────────────┐
         │   src/run.py       │   entrypoint: mints run_id, opens SQLite
         │   (trigger handler)│   checkpointer, streams the LangGraph
         └─────────┬──────────┘
                   ▼
   ┌───────────────────────────────────────────────────────────┐
   │                    LangGraph orchestration                  │
   │                                                               │
   │   START ──▶ planner (gpt-4o: per-competitor query planning) │
   │                │                                             │
   │                ▼  Send() fan-out — parallel branches         │
   │   ┌─────────────┬─────────────┬─────────────┐               │
   │   │ research    │ research    │ research    │  each branch: │
   │   │ [Company A] │ [Company B] │ [Company C] │  web_search()  │
   │   │             │             │             │  tool call →   │
   │   │             │             │             │  gpt-4o-mini   │
   │   │             │             │             │  summarize     │
   │   └──────┬──────┴──────┬──────┴──────┬──────┘               │
   │          └─────────────┼─────────────┘                      │
   │                        ▼                                     │
   │                     verify   (fetch_page() tool +            │
   │                                gpt-4o-mini judge per claim,  │
   │                                 requires 2+ corroborating     │
   │                                 sources to mark "verified")   │
   │                        │                                     │
   │                        ▼                                     │
   │                   synthesize  (gpt-4o narrative authoring +  │
   │                                deterministic markdown render, │
   │                                notify_approver() → Slack)     │
   │                        │                                     │
   │                        ▼                                     │
   │                human_approval   <-- interrupt() HALTS HERE   │
   │                        │            state checkpointed to     │
   │           ┌────────────┴────────────┐  SQLite; process exits  │
   │           ▼ approved                ▼ rejected                │
   │        deliver                   rejected                     │
   │     (send_report_email(),         (logged, run marked          │
   │      falls back to disk)           "rejected", no send)        │
   │           │                                                     │
   │           ▼                                                     │
   │          END                                                    │
   └───────────────────────────────────────────────────────────┘
                   │
                   ▼
   ┌─────────────────────────────┐
   │ SQLite ledger (data/*.db)    │  runs, node_events, llm_calls tables
   │  → cost_tracker.py           │  power the cost/reliability report
   │  → db.reliability_summary()  │
   └─────────────────────────────┘

    Resume path (separate process, arbitrary time later):
    Slack "Approve" link ──▶ GET /approve/{run_id} (webhook_server.py)
       OR
    CLI: python -m src.approve_run <run_id> --approve
       │
       ▼
    loads SqliteSaver checkpoint by thread_id=run_id,
    graph.stream(Command(resume={"status": "approved"}), config)
    → resumes human_approval node → routes to deliver → END
```

## Why this is real agentic behavior, not a prompt chain

- **Task planning/decomposition**: `planner_node` turns a flat list of
  company names into an explicit ordered plan of targeted research
  queries, using the LLM's judgment about what's actually worth searching
  for per company — not a hardcoded template.
- **Tool use (function calling)**: `web_search`, `fetch_page`, `verify_claim`
  are registered as OpenAI-style function-calling tool schemas
  (`tools/*.py`, `*_SCHEMA` dicts) that agent nodes invoke; the agent
  decides which sources to re-verify, not a human.
- **Multi-step reasoning with state/memory**: `GraphState` (`src/state.py`)
  accumulates findings, verified claims, errors, costs, and timings across
  every node in the run. The synthesis step's output is conditioned on
  what verification found, which is conditioned on what research found —
  genuine sequential dependency, not independent parallel prompts.
  `Annotated[list[...], operator.add]` reducers let parallel research
  branches merge their results back into one shared state automatically.
- **Error handling and retries**: every external call (LLM, search,
  scrape, Slack, SMTP) goes through `src/retry.py`'s exponential-backoff
  decorator. Per-branch failures (e.g. one competitor's search API is
  down) are caught, logged to `state["errors"]`, and don't abort the rest
  of the run — see `output/cost_reliability_report.md` for a real
  captured example.
- **Human-in-the-loop checkpoint for consequential actions**: the one
  action with an external, hard-to-undo effect (sending the report) is
  gated behind `interrupt()`. The graph provably halts — the OS process
  exits — and only resumes when a separate, later process supplies an
  explicit approval decision. This is verified by an automated test
  (`tests/test_graph.py::test_graph_pauses_for_human_approval`).

## 2026 job requirement mapping

| Requirement seen in 2026 AI/Automation Engineer postings | Where this project demonstrates it |
|---|---|
| "Experience with agent orchestration frameworks (LangGraph/CrewAI)" | `src/graph.py` — full LangGraph `StateGraph` with conditional edges, `Send` fan-out, and interrupt/resume |
| "Function calling / tool use with LLMs" | `tools/*.py` — OpenAI function-calling schemas, actually invoked by nodes |
| "Designing human-in-the-loop workflows for high-stakes automation" | `src/nodes/human_approval.py` + `webhook_server.py` approval endpoints |
| "Cost optimization across model tiers" | `src/config.py` `MODEL_PRICING_PER_1K` + deliberate gpt-4o vs. gpt-4o-mini split, justified per call site |
| "Building production monitoring/observability for AI systems" | `src/db.py` run/node/cost ledger + `output/cost_reliability_report.md` |
| "CI/CD and infrastructure-as-code for ML/AI systems" | `.github/workflows/*.yml`, `Dockerfile` |
| "Prompt engineering AND software engineering" | Structured JSON outputs, retries, typed state, tests — not just prompt text |

## Known limitations / what a v2 would fix

- `human_approval_node` re-executing on resume (a LangGraph interrupt
  characteristic) means any side effect placed there would double-fire;
  this is why the Slack notification lives in `synthesize_node` instead.
  Documented here so it doesn't read as an oversight.
- SQLite is used for both the run ledger and the LangGraph checkpointer —
  right choice for a single-instance/portfolio deployment, first thing to
  swap for Postgres + a hosted checkpoint store if this ran multi-instance
  in production.
- Search/verification quality is bounded by Tavily's index and by 2 web
  sources per claim; a v2 would add a dedicated news API and raise the
  corroboration bar for high-stakes claims (e.g. funding amounts).
