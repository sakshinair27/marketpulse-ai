"""
Node: human_approval
The human-in-the-loop checkpoint. This is what keeps the system from being
"fully unsupervised for risky actions": before anything is delivered
externally (email, Slack broadcast), the graph interrupts and hands control
back to a human via LangGraph's `interrupt()` + checkpointer. Delivery only
resumes when a human calls the approval webhook (webhook_server.py) or the
CLI (approve_run.py), which resumes the graph with Command(resume=...).

Consequential action gated here: sending the report externally. Research,
verification, and drafting all happen autonomously; only the "send it"
action requires a human decision — the standard shape of a responsible
agentic system.
"""
from __future__ import annotations

import logging
import time

from langgraph.errors import GraphInterrupt
from langgraph.types import interrupt

from src.db import finish_node, start_node
from src.state import GraphState

logger = logging.getLogger("marketpulse.nodes.human_approval")


def human_approval_node(state: GraphState) -> dict:
    """Pure interrupt checkpoint — no side effects here.

    Note: LangGraph re-executes a node's function from the top every time
    the graph resumes past an interrupt() call, so this node deliberately
    does nothing except call interrupt(). The Slack notification is sent
    exactly once, from synthesize_node, right after the report is produced
    and before this node ever runs — if it lived here it would fire twice
    (once on the initial pause, again on resume).
    """
    run_id = state["meta"]["run_id"]
    event_id = start_node(run_id, "human_approval")
    t0 = time.time()

    try:
        # Pauses graph execution here. The checkpointer persists state; the
        # graph resumes only when something calls
        # graph.invoke(Command(resume=<decision>), config={"configurable": {"thread_id": run_id}})
        decision = interrupt(
            {
                "message": "Report awaiting human approval before delivery.",
                "run_id": run_id,
                "report_path": state.get("report_path"),
            }
        )

        finish_node(event_id, "success")
        status = decision.get("status", "rejected") if isinstance(decision, dict) else "rejected"
        comment = decision.get("comment", "") if isinstance(decision, dict) else ""
        return {
            "approval_status": status,
            "approver_comment": comment,
            "node_timings": {"human_approval": round(time.time() - t0, 2)},
        }
    except GraphInterrupt:
        # Not an error: this is LangGraph's control-flow signal that the
        # graph is pausing here for the human checkpoint. It must propagate
        # unmodified so the runtime can persist the checkpoint and halt.
        raise
    except Exception as exc:  # noqa: BLE001
        finish_node(event_id, "failed", error=str(exc))
        logger.error("human_approval_node failed: %s", exc)
        return {"errors": [f"human_approval: {exc}"], "approval_status": "rejected"}
