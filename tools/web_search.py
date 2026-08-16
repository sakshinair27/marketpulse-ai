"""
Tool: web_search
Function-calling tool the research agent invokes to find recent public
information about a competitor (news, product launches, pricing changes,
funding). Backed by Tavily (LLM-oriented search API). Falls back to
deterministic fixtures in DEMO_MODE so the whole pipeline is runnable and
testable without a paid search API key.
"""
from __future__ import annotations

import logging

from src.config import settings
from src.retry import ToolError, with_retries
from src.state import SourceDoc

logger = logging.getLogger("marketpulse.tools.web_search")

# OpenAI function-calling schema for this tool, used when binding tools to the
# LangChain/LangGraph agent nodes.
WEB_SEARCH_SCHEMA = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Search the public web for recent news, product updates, pricing "
            "changes, or funding announcements about a specific company. "
            "Returns up to `max_results` sources with title, url, and snippet."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query, e.g. 'Anthropic pricing changes 2026'"},
                "max_results": {"type": "integer", "default": 5, "minimum": 1, "maximum": 10},
            },
            "required": ["query"],
        },
    },
}


_DEMO_FIXTURES: dict[str, list[SourceDoc]] = {
    "Anthropic": [
        {
            "url": "https://www.anthropic.com/news/claude-opus-4-6",
            "title": "Introducing Claude Opus 4.6",
            "snippet": "Anthropic announced Claude Opus 4.6 with improved agentic tool-use benchmarks and a 30% lower price than the prior Opus tier.",
            "published": "2026-07-22",
            "fetched_ok": True,
        },
        {
            "url": "https://techcrunch.com/2026/07/anthropic-enterprise-push",
            "title": "Anthropic doubles down on enterprise agents",
            "snippet": "Anthropic reported enterprise revenue tripled YoY, driven by Claude-powered coding and automation agents embedded in customer workflows.",
            "published": "2026-07-18",
            "fetched_ok": True,
        },
    ],
    "OpenAI": [
        {
            "url": "https://openai.com/index/gpt-5-1-updates",
            "title": "GPT-5.1 updates for developers",
            "snippet": "OpenAI released GPT-5.1 with lower latency function calling and expanded context windows for agentic workflows.",
            "published": "2026-07-30",
            "fetched_ok": True,
        },
        {
            "url": "https://www.reuters.com/technology/openai-pricing-2026",
            "title": "OpenAI adjusts API pricing tiers",
            "snippet": "OpenAI cut API pricing on its mid-tier reasoning models by 20%, intensifying competition with Anthropic and Google.",
            "published": "2026-07-25",
            "fetched_ok": True,
        },
    ],
    "Perplexity AI": [
        {
            "url": "https://www.perplexity.ai/blog/enterprise-search-2026",
            "title": "Perplexity launches Enterprise Search 2.0",
            "snippet": "Perplexity AI expanded its enterprise search product with agentic research workflows and citation-verified answers.",
            "published": "2026-07-20",
            "fetched_ok": True,
        },
    ],
}


@with_retries(max_attempts=3)
def _tavily_search(query: str, max_results: int) -> list[SourceDoc]:
    from tavily import TavilyClient  # imported lazily so demo mode has no hard dep

    if not settings.tavily_api_key:
        raise ToolError("TAVILY_API_KEY is not set")

    client = TavilyClient(api_key=settings.tavily_api_key)
    resp = client.search(query=query, max_results=max_results, search_depth="advanced")
    results: list[SourceDoc] = []
    for item in resp.get("results", []):
        results.append(
            SourceDoc(
                url=item.get("url", ""),
                title=item.get("title", ""),
                snippet=item.get("content", "")[:600],
                published=item.get("published_date"),
                fetched_ok=True,
            )
        )
    return results


def web_search(query: str, max_results: int = 5, competitor_hint: str | None = None) -> list[SourceDoc]:
    """Entry point called by the research node. In DEMO_MODE returns fixture
    data keyed on `competitor_hint` so demo runs are deterministic and free.
    """
    if settings.demo_mode:
        logger.info("DEMO_MODE web_search query=%r", query)
        return _DEMO_FIXTURES.get(competitor_hint, [])

    try:
        return _tavily_search(query, max_results)
    except Exception as exc:  # noqa: BLE001 - tool boundary, must not crash the graph
        logger.error("web_search failed for query=%r: %s", query, exc)
        raise ToolError(f"web_search failed: {exc}") from exc
