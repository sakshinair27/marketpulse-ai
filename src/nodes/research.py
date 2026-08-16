"""
Node: research
Executes the plan: for each competitor, calls the web_search tool, then
uses the CHEAP model to summarize the raw sources into a short findings
summary and a list of candidate factual claims (this is the "high volume,
low reasoning depth" step the cheap model is deliberately reserved for).
Per-competitor failures are caught and recorded in state["errors"] without
aborting the rest of the run -- one dead source/competitor shouldn't sink
an otherwise-successful multi-competitor report.
"""
from __future__ import annotations

import logging
import time

from src.config import settings
from src.db import finish_node, start_node
from src.llm_client import call_llm_json
from src.retry import ToolError
from src.state import CompetitorFindings, GraphState
from tools.web_search import web_search

logger = logging.getLogger("marketpulse.nodes.research")

_SUMMARIZE_PROMPT = (
    "You summarize raw search results about a company for a competitive "
    "intelligence report. Given a list of sources (title/snippet pairs), "
    "produce strict JSON: {\"summary\": \"2-3 sentence neutral summary\", "
    "\"claims\": [\"factual claim 1\", \"factual claim 2\", ...]}. Claims must "
    "be short, specific, checkable statements (e.g. 'Anthropic cut Opus "
    "pricing by 30%'), max 4 claims, derived only from the given sources."
)


def research_node_for(competitor: str):
    """Returns a node function bound to one competitor, so LangGraph can fan
    these out as parallel branches (Send API) for real concurrent tool use
    rather than a sequential for-loop. The search query itself is pulled
    from state["plan"] (written by the planner node) at execution time, so
    the bound node always uses the planner's latest query rather than a
    value baked in at graph-build time.
    """

    def _node(state: GraphState) -> dict:
        run_id = state["meta"]["run_id"]
        event_id = start_node(run_id, f"research[{competitor}]")
        t0 = time.time()
        try:
            query = _query_for(state, competitor)
            sources = web_search(query, max_results=5, competitor_hint=competitor)
            if not sources:
                raise ToolError(f"no sources found for {competitor}")

            source_text = "\n".join(f"- {s['title']}: {s['snippet']}" for s in sources)
            result = call_llm_json(
                run_id,
                node_name=f"research.summarize[{competitor}]",
                messages=[
                    {"role": "system", "content": _SUMMARIZE_PROMPT},
                    {"role": "user", "content": f"Company: {competitor}\n\nSources:\n{source_text}"},
                ],
                model=settings.cheap_model,
                demo_response={
                    "summary": f"{competitor} shipped notable product and pricing updates this period, per {len(sources)} sources.",
                    "claims": [s["snippet"][:120] for s in sources[:2]],
                },
            )

            finding = CompetitorFindings(
                competitor=competitor,
                raw_sources=sources,
                summary=result.get("summary", ""),
                claims=result.get("claims", []),
            )
            finish_node(event_id, "success")
            return {
                "findings": [finding],
                "node_timings": {f"research[{competitor}]": round(time.time() - t0, 2)},
            }
        except Exception as exc:  # noqa: BLE001
            finish_node(event_id, "failed", error=str(exc))
            logger.error("research_node failed for competitor=%s: %s", competitor, exc)
            return {
                "findings": [CompetitorFindings(competitor=competitor, raw_sources=[], summary="", claims=[])],
                "errors": [f"research[{competitor}]: {exc}"],
            }

    return _node


def _query_for(state: GraphState, competitor: str) -> str:
    watchlist = state.get("watchlist", [])
    plan = state.get("plan", [])
    if competitor in watchlist and len(plan) == len(watchlist):
        return plan[watchlist.index(competitor)]
    return f"{competitor} news 2026"
