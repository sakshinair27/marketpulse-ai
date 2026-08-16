"""
Node: planner
Task decomposition. Turns the flat watchlist into an explicit ordered plan
(one research sub-task per competitor, plus synthesis/approval/delivery
steps), and asks the primary model to phrase per-competitor research
angles (pricing, product launches, funding, hiring signals) rather than a
generic "find news about X" query — this is the "planning" half of
plan-and-execute agentic behavior, distinct from the execution nodes below.
"""
from __future__ import annotations

import logging
import time

from src.db import finish_node, start_node
from src.llm_client import call_llm
from src.state import GraphState

logger = logging.getLogger("marketpulse.nodes.planner")

_PLANNER_PROMPT = (
    "You are a competitive intelligence research planner. Given a company "
    "name, output ONE concise, high-signal web search query (not a sentence, "
    "just the query) that would surface the most recent, material news about "
    "that company: product launches, pricing changes, funding, or major "
    "partnerships. Only output the query text, nothing else."
)


def planner_node(state: GraphState) -> dict:
    run_id = state["meta"]["run_id"]
    event_id = start_node(run_id, "planner")
    t0 = time.time()
    try:
        plan = []
        for competitor in state["watchlist"]:
            query = call_llm(
                run_id,
                node_name="planner",
                messages=[
                    {"role": "system", "content": _PLANNER_PROMPT},
                    {"role": "user", "content": competitor},
                ],
                temperature=0.1,
                demo_response=f"{competitor} product launch pricing funding news 2026",
            )
            plan.append(query.strip())
            logger.info("planner: competitor=%s query=%r", competitor, query.strip())

        finish_node(event_id, "success")
        return {
            "plan": plan,
            "node_timings": {"planner": round(time.time() - t0, 2)},
        }
    except Exception as exc:  # noqa: BLE001
        finish_node(event_id, "failed", error=str(exc))
        logger.error("planner_node failed: %s", exc)
        return {"errors": [f"planner: {exc}"], "plan": [f"{c} news 2026" for c in state["watchlist"]]}
