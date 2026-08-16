"""
Node: verify
Cross-source fact verification pass over every claim surfaced during
research. This is the guardrail node: it re-fetches source pages and uses
tools.fact_checker.verify_claim to require 2+ independent corroborating
sources before a claim is presented as fact in the final report. Claims
that fail verification are still reported, but visibly flagged rather than
silently dropped or silently trusted.
"""
from __future__ import annotations

import logging
import time

from src.db import finish_node, start_node
from src.state import GraphState, VerifiedClaim
from tools.fact_checker import verify_claim

logger = logging.getLogger("marketpulse.nodes.verify")


def verify_node(state: GraphState) -> dict:
    run_id = state["meta"]["run_id"]
    event_id = start_node(run_id, "verify")
    t0 = time.time()
    verified: list[VerifiedClaim] = []
    errors: list[str] = []

    try:
        for finding in state.get("findings", []):
            competitor = finding["competitor"]
            for claim in finding["claims"]:
                try:
                    result = verify_claim(run_id, claim, finding["raw_sources"])
                    if result is not None:
                        result["competitor"] = competitor
                        verified.append(result)
                except Exception as exc:  # noqa: BLE001 - one bad claim shouldn't kill the pass
                    logger.warning("verify_claim failed for claim=%r: %s", claim, exc)
                    errors.append(f"verify[{competitor}]: {exc}")

        finish_node(event_id, "success" if not errors else "retried")
        return {
            "verified_claims": verified,
            "errors": errors,
            "node_timings": {"verify": round(time.time() - t0, 2)},
        }
    except Exception as exc:  # noqa: BLE001
        finish_node(event_id, "failed", error=str(exc))
        logger.error("verify_node failed: %s", exc)
        return {"errors": [f"verify: {exc}"]}
