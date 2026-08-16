"""
Node: deliver
Runs only after human approval. Emails the final report (falls back to
"saved to disk" if SMTP isn't configured, which is a valid outcome in a
demo environment, not a failure) and marks the run as delivered.
"""
from __future__ import annotations

import logging
import time

from src.db import finish_node, start_node
from src.state import GraphState
from tools.notifier import send_report_email

logger = logging.getLogger("marketpulse.nodes.deliver")


def deliver_node(state: GraphState) -> dict:
    run_id = state["meta"]["run_id"]
    event_id = start_node(run_id, "deliver")
    t0 = time.time()

    try:
        emailed = send_report_email(run_id, state.get("report_markdown", ""))
        channel = "email" if emailed else f"disk:{state.get('report_path')}"
        finish_node(event_id, "success")
        logger.info("Report delivered for run_id=%s via %s", run_id, channel)
        return {
            "delivered": True,
            "delivery_channel": channel,
            "node_timings": {"deliver": round(time.time() - t0, 2)},
        }
    except Exception as exc:  # noqa: BLE001
        finish_node(event_id, "failed", error=str(exc))
        logger.error("deliver_node failed: %s", exc)
        return {"errors": [f"deliver: {exc}"], "delivered": False}


def rejected_node(state: GraphState) -> dict:
    """Terminal node when a human rejects the report. Logs the rejection so
    it shows up distinctly in the reliability report (rejected != failed).
    """
    logger.info(
        "Run %s rejected by approver. Comment: %s",
        state["meta"]["run_id"],
        state.get("approver_comment", ""),
    )
    return {"delivered": False, "delivery_channel": "none:rejected"}
