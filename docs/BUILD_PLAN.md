# 7-Day Build Plan

A realistic day-by-day plan for building this project from scratch
(useful if you're rebuilding it yourself to internalize the code, or
explaining your process in an interview).

## Day 1 — Scope and skeleton
- Pick the workflow (competitive intel vs. inbox triage vs. pipeline
  monitoring) — write one paragraph on why it's a real business workflow,
  not a toy. Sanity-check it against 5-10 real "AI Engineer" job postings.
- Scaffold the repo: `/src`, `/tools`, `/tests`, `.env.example`,
  `requirements.txt`.
- Define `GraphState` (the shared memory schema) before writing any node —
  this forces you to think through the full data flow up front.
- **Milestone:** repo skeleton committed, state schema reviewed against the
  workflow's actual steps.

## Day 2 — Tools first, orchestration second
- Build each tool (`web_search`, `fetch_page`, `verify_claim`,
  `render_report`, `notify_approver`/`send_report_email`) as a standalone,
  independently testable function with a function-calling schema.
- Add a `DEMO_MODE` fixture path to every tool from day one — this is what
  lets you develop and test the orchestration logic without burning API
  credits on every iteration.
- **Milestone:** every tool has a unit test and runs standalone in demo mode.

## Day 3 — Retry, cost tracking, logging infra
- Build `src/retry.py` (exponential backoff decorator), `src/db.py`
  (SQLite ledger: runs / node_events / llm_calls), `src/cost_tracker.py`,
  `src/logging_config.py`.
- Wire cost tracking into a thin LLM client wrapper (`src/llm_client.py`)
  so every call site gets it for free instead of instrumenting each node
  separately.
- **Milestone:** `record_llm_usage()` writes a real row to SQLite; a
  script can print `reliability_summary()` even with zero runs.

## Day 4 — LangGraph orchestration
- Write each node (`planner`, `research`, `verify`, `synthesize`) as a
  pure function `(GraphState) -> dict`, using the tools from Day 2.
- Wire the graph: `StateGraph`, conditional edges, `Send()` fan-out for
  parallel research branches.
- Get a full run working end-to-end in demo mode, stopping short of the
  human checkpoint (route straight to delivery for now).
- **Milestone:** `python -m src.run` completes a full run and produces a
  markdown report on disk.

## Day 5 — Human-in-the-loop checkpoint
- Insert the `human_approval` node with `interrupt()`, wire the SQLite
  checkpointer (`SqliteSaver`) so state survives process exit.
- Build `approve_run.py` (CLI resume) and prove the pause/resume cycle
  works: run, watch it halt, resume in a **separate process invocation**,
  confirm delivery only happens after resume.
- Write the two most important tests in the whole repo:
  `test_graph_pauses_for_human_approval` and
  `test_graph_resumes_and_delivers_on_approval`.
- **Milestone:** a human genuinely has to take an action for the report to
  send — verified by an automated test, not just a demo.

## Day 6 — Triggers, delivery, containerization
- Build `webhook_server.py` (FastAPI): `/trigger`, `/approve/{run_id}`,
  `/reject/{run_id}`, `/runs/{run_id}`.
- Write the GitHub Actions scheduled workflow (`scheduled_run.yml`) and CI
  workflow (`ci.yml`, running the test suite in `DEMO_MODE`).
- Write the `Dockerfile`.
- **Milestone:** `workflow_dispatch` triggers a real run in GitHub Actions;
  CI is green on a clean clone.

## Day 7 — Artifacts, docs, polish
- Run the pipeline for real (several approved runs + one rejection + one
  seeded failure case) to generate genuine sample artifacts:
  `sample_run_log.md`, `sample_report.md`, `cost_reliability_report.md`.
- Write the README (architecture, setup, walkthrough, results, "why this
  matters"), `ARCHITECTURE.md`, this build plan, and the resume/pitch doc.
- Re-run the full test suite one more time on a clean checkout to confirm
  nothing was hand-edited out of sync with the code.
- **Milestone:** a stranger can `git clone`, follow the README, and get a
  working run — plus you have a resume-ready artifact set already committed.
