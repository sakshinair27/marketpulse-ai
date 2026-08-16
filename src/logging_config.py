"""
Structured logging setup. Every log line includes the run_id so a single
run's trace can be grepped out of a shared log file -- important once this
runs on a schedule and produces many interleaved runs over time.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

LOG_DIR = Path("./data/logs")


def configure_logging(run_id: str | None = None) -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("marketpulse")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter(
        f"%(asctime)s | run={run_id or '-'} | %(levelname)-7s | %(name)s | %(message)s"
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)
    logger.addHandler(stream_handler)

    file_handler = logging.FileHandler(LOG_DIR / f"{run_id or 'app'}.log")
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    return logger
