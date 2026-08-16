#!/usr/bin/env python
"""
CLI resume path for the human-in-the-loop checkpoint. Lets an approver
resume a paused run from a terminal instead of clicking the Slack/webhook
link -- useful for local demos and for the interview walkthrough ("here's
me approving the report that triggers delivery").

Usage:
    python -m src.approve_run run_20260816_120000_ab12cd --approve
    python -m src.approve_run run_20260816_120000_ab12cd --reject --comment "pricing claim looks stale, rerun"
"""
from __future__ import annotations

import argparse
import sqlite3
import sys

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from src.db import finish_run, init_db
from src.graph import build_graph, get_checkpointer_conn_string
from src.logging_config import configure_logging


def resume_run(run_id: str, approved: bool, comment: str = "") -> None:
    logger = configure_logging(run_id)
    init_db()

    conn = sqlite3.connect(get_checkpointer_conn_string(), check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    graph = build_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": run_id}}

    decision = {"status": "approved" if approved else "rejected", "comment": comment}
    logger.info("Resuming run_id=%s with decision=%s", run_id, decision)

    final_event = None
    for event in graph.stream(Command(resume=decision), config=config, stream_mode="values"):
        final_event = event

    status = "success" if (final_event or {}).get("delivered") else "rejected"
    finish_run(run_id, status)
    logger.info("Run %s resumed and finished with status=%s", run_id, status)
    print(f"run_id={run_id} status={status}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Approve or reject a pending MarketPulse AI report.")
    parser.add_argument("run_id")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--approve", action="store_true")
    group.add_argument("--reject", action="store_true")
    parser.add_argument("--comment", default="")
    args = parser.parse_args()

    resume_run(args.run_id, approved=args.approve, comment=args.comment)


if __name__ == "__main__":
    sys.exit(main() or 0)
