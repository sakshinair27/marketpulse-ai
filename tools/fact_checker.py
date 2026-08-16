"""
Tool: verify_claim
Cross-source fact verification. For each candidate claim extracted during
research, this re-fetches the source page (via tools.scraper.fetch_page)
and asks the CHEAP model to judge, strictly from the fetched text, whether
the claim is supported. A claim is only marked "verified" if at least 2
independent sources corroborate it -- this is the guardrail against an LLM
hallucinating a competitor detail and it silently ending up in the report.
"""
from __future__ import annotations

import logging

from src.config import settings
from src.llm_client import call_llm_json
from src.state import SourceDoc, VerifiedClaim
from tools.scraper import fetch_page

logger = logging.getLogger("marketpulse.tools.fact_checker")

VERIFY_CLAIM_SCHEMA = {
    "type": "function",
    "function": {
        "name": "verify_claim",
        "description": "Check whether a claim is supported by a source's fetched page text. Returns supported: bool, quote: str.",
        "parameters": {
            "type": "object",
            "properties": {
                "claim": {"type": "string"},
                "source_url": {"type": "string"},
            },
            "required": ["claim", "source_url"],
        },
    },
}

_JUDGE_SYSTEM_PROMPT = (
    "You are a fact-verification judge. You will be given a CLAIM and the "
    "TEXT of a source page. Decide whether the TEXT directly supports the "
    "CLAIM. Do not use outside knowledge. Respond with strict JSON: "
    '{"supported": true|false, "quote": "<supporting excerpt or empty string>"}.'
)


def _judge_claim_against_text(run_id: str, claim: str, page_text: str) -> dict:
    messages = [
        {"role": "system", "content": _JUDGE_SYSTEM_PROMPT},
        {"role": "user", "content": f"CLAIM: {claim}\n\nTEXT:\n{page_text}"},
    ]
    return call_llm_json(
        run_id,
        node_name="verify.judge",
        messages=messages,
        model=settings.cheap_model,  # cheap model: binary judgment task, not deep reasoning
        demo_response={"supported": True, "quote": "Fixture corroboration for demo mode."},
    )


def verify_claim(run_id: str, claim: str, candidate_sources: list[SourceDoc]) -> VerifiedClaim | None:
    """Attempts to corroborate `claim` against up to 3 candidate sources.
    Returns a VerifiedClaim with status verified/unverified/contradicted
    based on how many independent sources corroborate it.
    """
    corroborations: list[str] = []
    for src in candidate_sources[:3]:
        try:
            text = fetch_page(src["url"])
        except Exception as exc:  # noqa: BLE001 - a single dead source shouldn't kill verification
            logger.warning("verify_claim: fetch_page failed for %s: %s", src["url"], exc)
            continue

        judgement = _judge_claim_against_text(run_id, claim, text)
        if judgement.get("supported"):
            corroborations.append(src["url"])

    if len(corroborations) >= 2:
        status = "verified"
        confidence = min(0.95, 0.5 + 0.2 * len(corroborations))
    elif len(corroborations) == 1:
        status = "unverified"  # single-source: reported but flagged, not treated as fact
        confidence = 0.5
    else:
        status = "contradicted"
        confidence = 0.1

    return VerifiedClaim(
        claim=claim,
        competitor="",  # filled by caller
        status=status,
        corroborating_sources=corroborations,
        confidence=confidence,
    )
