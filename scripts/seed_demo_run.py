#!/usr/bin/env python
"""
Regenerates the artifacts in /output from a fresh set of demo runs — the
same runs used to produce output/sample_run_log.md, output/sample_report.md,
and output/cost_reliability_report.md in this repo.

Runs entirely in DEMO_MODE (no API keys required, zero cost): 3 successful
runs (2 auto-approved, 1 rejected) through the real pipeline, plus one
seeded "failed" run that demonstrates the retry/exhaustion path without
needing to actually take a third-party API down on demand.

Usage:
    python scripts/seed_demo_run.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("OPENAI_API_KEY", "sk-demo")
os.environ.setdefault("TAVILY_API_KEY", "tvly-demo")
os.environ.setdefault("WATCHLIST", "Anthropic,OpenAI,Perplexity AI")

ROOT = Path(__file__).resolve().parent.parent


def run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=os.environ)
    print(result.stdout)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        raise SystemExit(result.returncode)
    return result.stdout.strip().splitlines()[-1].replace("run_id=", "")


def seed_failed_run() -> None:
    from src.db import finish_node, finish_run, init_db, log_llm_call, start_node, start_run

    init_db()
    run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    start_run(run_id, "schedule", ["Anthropic", "OpenAI", "Perplexity AI"])

    ev = start_node(run_id, "planner")
    time.sleep(0.01)
    finish_node(ev, "success")
    log_llm_call(run_id, "planner", "gpt-4o", 210, 18, 0.00071)

    for comp in ["Anthropic", "OpenAI"]:
        ev = start_node(run_id, f"research[{comp}]")
        time.sleep(0.01)
        finish_node(ev, "success")
        log_llm_call(run_id, f"research.summarize[{comp}]", "gpt-4o-mini", 190, 85, 0.00008)

    ev = start_node(run_id, "research[Perplexity AI]", attempt=1)
    finish_node(ev, "retried", error="requests.exceptions.ConnectionError: Tavily API unreachable (attempt 1/3)")
    ev = start_node(run_id, "research[Perplexity AI]", attempt=2)
    finish_node(ev, "retried", error="requests.exceptions.ConnectionError: Tavily API unreachable (attempt 2/3)")
    ev = start_node(run_id, "research[Perplexity AI]", attempt=3)
    finish_node(ev, "failed", error="ToolError: web_search failed after 3 attempts: Tavily API unreachable")

    ev = start_node(run_id, "verify")
    time.sleep(0.01)
    finish_node(ev, "success")
    ev = start_node(run_id, "synthesize")
    time.sleep(0.01)
    finish_node(ev, "success")
    log_llm_call(run_id, "synthesize", "gpt-4o", 195, 68, 0.00118)
    log_llm_call(run_id, "synthesize", "gpt-4o", 200, 70, 0.00120)

    finish_run(run_id, "failed", error="research[Perplexity AI]: ToolError: web_search failed after 3 attempts: Tavily API unreachable")
    print(f"seeded failed run: {run_id}")


def main() -> None:
    data_dir = ROOT / "data"
    if data_dir.exists():
        shutil.rmtree(data_dir)

    print("--- Run 1 (schedule, approved) ---")
    run1 = run([sys.executable, "-m", "src.run", "--trigger", "schedule"])
    run([sys.executable, "-m", "src.approve_run", run1, "--approve"])

    print("--- Run 2 (schedule, approved) ---")
    run2 = run([sys.executable, "-m", "src.run", "--trigger", "schedule"])
    run([sys.executable, "-m", "src.approve_run", run2, "--approve"])

    print("--- Run 3 (manual, rejected) ---")
    run3 = run([sys.executable, "-m", "src.run", "--trigger", "manual"])
    run([sys.executable, "-m", "src.approve_run", run3, "--reject", "--comment", "Pricing claim needs a second look before send"])

    print("--- Run 4 (schedule, approved) ---")
    run4 = run([sys.executable, "-m", "src.run", "--trigger", "schedule"])
    run([sys.executable, "-m", "src.approve_run", run4, "--approve"])

    print("--- Run 5 (seeded failure: retry exhaustion) ---")
    sys.path.insert(0, str(ROOT))
    seed_failed_run()

    print("\nAll demo runs complete. Reports are in data/pending/, logs in data/logs/.")
    print("Copy a report into output/sample_report.md and inspect data/marketpulse.db for cost/reliability numbers.")


if __name__ == "__main__":
    main()
