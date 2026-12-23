"""
SQLite-backed run ledger: one row per run, one row per node execution, one
row per LLM call (for cost). This is what powers the cost/reliability
report -- success rate, avg completion time, cost per run -- from real
recorded numbers instead of hand-waving.

SQLite (not a hosted DB) is a deliberate choice for a project this size:
zero infra to stand up, commits to git-ignored ./data, and is trivially
swappable for Postgres later (see README "Productionizing" section) --
that tradeoff awareness is itself part of the signal this project sends.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from pathlib import Path

from src.config import settings
from tools import tracing

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    trigger TEXT NOT NULL,
    started_at REAL NOT NULL,
    finished_at REAL,
    status TEXT NOT NULL DEFAULT 'running',   -- running|success|failed|awaiting_approval|rejected
    watchlist TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS node_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    node_name TEXT NOT NULL,
    started_at REAL NOT NULL,
    finished_at REAL,
    status TEXT NOT NULL DEFAULT 'running',   -- running|success|failed|retried
    attempt INTEGER NOT NULL DEFAULT 1,
    error TEXT,
    FOREIGN KEY(run_id) REFERENCES runs(run_id)
);

CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    node_name TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    ts REAL NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(run_id)
);
"""


def get_conn() -> sqlite3.Connection:
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db() -> None:
    with contextlib.closing(get_conn()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def start_run(run_id: str, trigger: str, watchlist: list[str]) -> None:
    with contextlib.closing(get_conn()) as conn:
        conn.execute(
            "INSERT INTO runs (run_id, trigger, started_at, watchlist) VALUES (?, ?, ?, ?)",
            (run_id, trigger, time.time(), json.dumps(watchlist)),
        )
        conn.commit()
    tracing.start_run_trace(run_id, trigger, watchlist)


def finish_run(run_id: str, status: str, error: str | None = None) -> None:
    with contextlib.closing(get_conn()) as conn:
        conn.execute(
            "UPDATE runs SET finished_at = ?, status = ?, error = ? WHERE run_id = ?",
            (time.time(), status, error, run_id),
        )
        conn.commit()
    tracing.finish_run_trace(run_id, status, error)


_event_id_to_run_node: dict[int, tuple[str, str]] = {}


def start_node(run_id: str, node_name: str, attempt: int = 1) -> int:
    with contextlib.closing(get_conn()) as conn:
        cur = conn.execute(
            "INSERT INTO node_events (run_id, node_name, started_at, attempt) VALUES (?, ?, ?, ?)",
            (run_id, node_name, time.time(), attempt),
        )
        conn.commit()
        event_id = cur.lastrowid
        _event_id_to_run_node[event_id] = (run_id, node_name)
        tracing.start_node_span(run_id, node_name, attempt)
        return event_id


def finish_node(event_id: int, status: str, error: str | None = None) -> None:
    with contextlib.closing(get_conn()) as conn:
        conn.execute(
            "UPDATE node_events SET finished_at = ?, status = ?, error = ? WHERE id = ?",
            (time.time(), status, error, event_id),
        )
        conn.commit()
    run_node = _event_id_to_run_node.pop(event_id, None)
    if run_node is not None:
        tracing.end_node_span(run_node[0], run_node[1], status, error)


def log_llm_call(run_id: str, node_name: str, model: str, prompt_tokens: int, completion_tokens: int, cost_usd: float) -> None:
    with contextlib.closing(get_conn()) as conn:
        conn.execute(
            "INSERT INTO llm_calls (run_id, node_name, model, prompt_tokens, completion_tokens, cost_usd, ts) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, node_name, model, prompt_tokens, completion_tokens, cost_usd, time.time()),
        )
        conn.commit()
    tracing.log_generation(run_id, node_name, model, prompt_tokens, completion_tokens, cost_usd)


def reliability_summary() -> dict:
    """Aggregate success rate, avg duration, and total/avg cost across all runs."""
    with contextlib.closing(get_conn()) as conn:
        conn.row_factory = sqlite3.Row
        runs = conn.execute("SELECT * FROM runs").fetchall()
        costs = conn.execute(
            "SELECT run_id, SUM(cost_usd) as total_cost FROM llm_calls GROUP BY run_id"
        ).fetchall()
        cost_by_run = {r["run_id"]: r["total_cost"] for r in costs}

        total = len(runs)
        succeeded = sum(1 for r in runs if r["status"] == "success")
        failed = sum(1 for r in runs if r["status"] == "failed")
        durations = [
            (r["finished_at"] - r["started_at"])
            for r in runs
            if r["finished_at"] is not None
        ]
        run_costs = [cost_by_run.get(r["run_id"], 0.0) for r in runs]

        return {
            "total_runs": total,
            "succeeded": succeeded,
            "failed": failed,
            "success_rate_pct": round(100 * succeeded / total, 1) if total else 0.0,
            "avg_duration_sec": round(sum(durations) / len(durations), 1) if durations else 0.0,
            "avg_cost_usd": round(sum(run_costs) / len(run_costs), 4) if run_costs else 0.0,
            "total_cost_usd": round(sum(run_costs), 4),
        }
