#!/usr/bin/env python
"""
Main entrypoint. This is what the scheduled trigger (GitHub Actions cron)
and the on-demand webhook both call to kick off a run.

Usage:
    python -m src.run --trigger schedule
    python -m src.run --trigger manual
    DEMO_MODE=true python -m src.run --trigger manual   # no API keys needed

The graph runs up through human_approval, where it deliberately halts
(interrupt). This process then exits with the run marked "awaiting_approval"
in the DB — delivery happens later, in a separate process, when a human
approves via approve_run.py or the webhook server. This mirrors real
production automation: the trigger that starts a job and the actor that
approves a risky step are different processes at different times.
"""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timezone

from langgraph.checkpoint.sqlite import SqliteSaver

from src.config import settings
from src.db import finish_run, init_db, start_run
from src.graph import build_graph, get_checkpointer_conn_string
from src.logging_config import configure_logging
from src.state import GraphState


def run_pipeline(trigger: str = "manual", watchlist: list[str] | None = None) -> str:
    run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    logger = configure_logging(run_id)
    init_db()

    wl = watchlist or settings.watchlist
    start_run(run_id, trigger, wl)
    logger.info("=== MarketPulse AI run started: run_id=%s trigger=%s watchlist=%s ===", run_id, trigger, wl)

    initial_state: GraphState = {
        "meta": {"run_id": run_id, "started_at": datetime.now(timezone.utc).isoformat(), "trigger": trigger},
        "watchlist": wl,
        "plan": [],
        "findings": [],
        "verified_claims": [],
        "errors": [],
        "token_usage": {},
        "node_timings": {},
    }

    import sqlite3

    conn = sqlite3.connect(get_checkpointer_conn_string(), check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    graph = build_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": run_id}}

    try:
        for event in graph.stream(initial_state, config=config, stream_mode="values"):
            last_event = event

        # If the graph is paused (interrupted), it stopped at human_approval.
        state_snapshot = graph.get_state(config)
        if state_snapshot.next:
            logger.info(
                "Run %s is now AWAITING APPROVAL (paused at node(s): %s). "
                "Report saved to %s. Approve with: python -m src.approve_run %s --approve",
                run_id, state_snapshot.next, last_event.get("report_path"), run_id,
            )
            finish_run(run_id, "awaiting_approval")
        else:
            errors = last_event.get("errors", [])
            status = "success" if last_event.get("delivered") else ("failed" if errors else "success")
            finish_run(run_id, status, error="; ".join(errors) if errors else None)
            logger.info("Run %s finished with status=%s", run_id, status)

    except Exception as exc:  # noqa: BLE001
        logger.exception("Run %s crashed: %s", run_id, exc)
        finish_run(run_id, "failed", error=str(exc))
        raise

    return run_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the MarketPulse AI competitive-intelligence pipeline.")
    parser.add_argument("--trigger", default="manual", choices=["manual", "schedule", "webhook"])
    parser.add_argument("--watchlist", default=None, help="Comma-separated override of the configured watchlist")
    args = parser.parse_args()

    watchlist = [w.strip() for w in args.watchlist.split(",")] if args.watchlist else None
    run_id = run_pipeline(trigger=args.trigger, watchlist=watchlist)
    print(f"run_id={run_id}")


if __name__ == "__main__":
    sys.exit(main() or 0)
