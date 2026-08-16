"""
Tool: fetch_page
Fetches and extracts clean text from a source URL so the verification node
can check whether a claim is actually supported by the page content, rather
than trusting the search snippet alone. This is what makes verification
real: it re-reads the primary source instead of re-summarizing a summary.
"""
from __future__ import annotations

import logging

import requests
from bs4 import BeautifulSoup

from src.config import settings
from src.retry import ToolError, with_retries

logger = logging.getLogger("marketpulse.tools.scraper")

FETCH_PAGE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "fetch_page",
        "description": "Fetch a URL and return its main readable text content (truncated to ~4000 chars) for fact verification.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
    },
}

_DEMO_PAGE_TEXT = (
    "This is fixture page content used in DEMO_MODE. It reiterates the "
    "headline claim from the source snippet so the verifier can corroborate "
    "it without a live network call."
)


@with_retries(max_attempts=3, retry_on=(requests.RequestException,))
def _fetch(url: str) -> str:
    resp = requests.get(
        url,
        timeout=10,
        headers={"User-Agent": "MarketPulseAI/1.0 (+competitive-intel-agent)"},
    )
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    text = " ".join(soup.get_text(separator=" ").split())
    return text[:4000]


def fetch_page(url: str) -> str:
    if settings.demo_mode:
        logger.info("DEMO_MODE fetch_page url=%r", url)
        return _DEMO_PAGE_TEXT

    try:
        return _fetch(url)
    except Exception as exc:  # noqa: BLE001
        logger.warning("fetch_page failed for url=%r: %s", url, exc)
        raise ToolError(f"fetch_page failed: {exc}") from exc
