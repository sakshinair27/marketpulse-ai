#!/usr/bin/env python
"""
FastAPI server providing:
  - POST /trigger        : on-demand / event-triggered run kickoff (the
                            "event trigger" alternative to the cron schedule
                            -- e.g. a webhook from a form submission, a
                            Zapier hook, or a manual "run now" button)
  - GET  /approve/{run_id}: human-in-the-loop approval link (clicked from
                            the Slack notification), resumes the paused graph
  - GET  /reject/{run_id} : rejection link
  - GET  /runs/{run_id}   : run status lookup
  - GET  /health          : liveness probe

Run with: uvicorn src.webhook_server:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from src.config import settings
from src.db import finish_run, get_conn, init_db
from src.graph import build_graph, get_checkpointer_conn_string
from src.run import run_pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="MarketPulse AI Webhook Server", lifespan=lifespan)


def _check_token(token: str) -> None:
    if token != settings.approval_secret:
        raise HTTPException(status_code=403, detail="Invalid or missing approval token")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/trigger")
def trigger_run(background_tasks: BackgroundTasks, watchlist: str | None = None):
    """Event-driven trigger. Runs the pipeline asynchronously and returns
    immediately with a run_id the caller can poll via /runs/{run_id}.
    """
    wl = [w.strip() for w in watchlist.split(",")] if watchlist else None
    background_tasks.add_task(run_pipeline, "webhook", wl)
    return {"status": "started", "note": "poll GET /runs to see the new run_id once created"}


@app.get("/approve/{run_id}")
def approve(run_id: str, token: str = Query(...)):
    _check_token(token)
    _resume(run_id, approved=True)
    return {"run_id": run_id, "status": "approved_and_delivered"}


@app.get("/reject/{run_id}")
def reject(run_id: str, token: str = Query(...), comment: str = ""):
    _check_token(token)
    _resume(run_id, approved=False, comment=comment)
    return {"run_id": run_id, "status": "rejected"}


def _resume(run_id: str, approved: bool, comment: str = "") -> None:
    conn = sqlite3.connect(get_checkpointer_conn_string(), check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    graph = build_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": run_id}}

    decision = {"status": "approved" if approved else "rejected", "comment": comment}
    final_event = None
    for event in graph.stream(Command(resume=decision), config=config, stream_mode="values"):
        final_event = event

    status = "success" if (final_event or {}).get("delivered") else "rejected"
    finish_run(run_id, status)


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    with get_conn() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="run not found")
        return dict(row)
