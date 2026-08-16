"""
Node: synthesize
Final report authoring. Uses the PRIMARY model (reasoning quality matters
here — this is the deliverable a human and, eventually, a CEO reads) to
write a neutral, well-structured narrative per competitor grounded strictly
in the verified findings, then hands off to tools.report_writer for
deterministic markdown rendering (tables, citations, badges).
"""
from __future__ import annotations

import logging
import time

from src.db import finish_node, start_node
from src.llm_client import call_llm
from src.state import GraphState
from tools.notifier import notify_approver
from tools.report_writer import render_report, save_report

logger = logging.getLogger("marketpulse.nodes.synthesize")

_NARRATIVE_PROMPT = (
    "You are a senior competitive intelligence analyst writing for an "
    "executive audience. Given a company's research summary and its "
    "verified claims (with status), write a tight 3-5 sentence narrative: "
    "what changed, why it matters competitively, and what to watch next. "
    "Be neutral and specific. Do not invent facts beyond what's given. If a "
    "claim is flagged unverified or contradicted, either omit it or note "
    "the uncertainty explicitly — never state it as settled fact."
)


def synthesize_node(state: GraphState) -> dict:
    run_id = state["meta"]["run_id"]
    event_id = start_node(run_id, "synthesize")
    t0 = time.time()

    try:
        narrative_by_competitor: dict[str, str] = {}
        for finding in state.get("findings", []):
            competitor = finding["competitor"]
            claims_for_competitor = [
                c for c in state.get("verified_claims", []) if c["competitor"] == competitor
            ]
            claims_text = "\n".join(
                f"- {c['claim']} [{c['status']}, confidence {c['confidence']:.0%}]" for c in claims_for_competitor
            ) or "(no claims extracted)"

            narrative = call_llm(
                run_id,
                node_name="synthesize",
                messages=[
                    {"role": "system", "content": _NARRATIVE_PROMPT},
                    {
                        "role": "user",
                        "content": f"Company: {competitor}\n\nResearch summary: {finding['summary']}\n\nClaims:\n{claims_text}",
                    },
                ],
                temperature=0.3,
                demo_response=(
                    f"{competitor} made several notable moves this period, including product and "
                    f"pricing updates corroborated across multiple sources. This signals continued "
                    f"investment in agentic/enterprise capabilities. Recommend monitoring next "
                    f"quarter's pricing page and product changelog for follow-through."
                ),
            )
            narrative_by_competitor[competitor] = narrative.strip()

        report_markdown = render_report(
            run_id=run_id,
            watchlist=state["watchlist"],
            narrative_by_competitor=narrative_by_competitor,
            findings=state.get("findings", []),
            verified_claims=state.get("verified_claims", []),
        )
        report_path = save_report(run_id, report_markdown, pending_dir=_pending_dir())

        # Notify the human approver exactly once, here, right after the
        # report exists — not in human_approval_node, which LangGraph
        # re-executes on resume and would otherwise double-send this.
        notify_approver(run_id=run_id, report_preview=report_markdown, watchlist=state["watchlist"])

        finish_node(event_id, "success")
        return {
            "report_markdown": report_markdown,
            "report_path": report_path,
            "approval_status": "pending",
            "node_timings": {"synthesize": round(time.time() - t0, 2)},
        }
    except Exception as exc:  # noqa: BLE001
        finish_node(event_id, "failed", error=str(exc))
        logger.error("synthesize_node failed: %s", exc)
        return {"errors": [f"synthesize: {exc}"]}


def _pending_dir() -> str:
    from src.config import settings

    return settings.pending_dir
