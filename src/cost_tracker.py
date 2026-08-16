"""
Per-call cost accounting. Wraps LLM invocations, computes USD cost from
token counts using MODEL_PRICING_PER_1K, writes each call to the llm_calls
table, and accumulates totals into graph state so the final report can
print "this run cost $0.0142" -- a number a hiring manager can sanity check,
not a vibe.
"""
from __future__ import annotations

import logging

from src.config import MODEL_PRICING_PER_1K
from src.db import log_llm_call

logger = logging.getLogger("marketpulse.cost")


def compute_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    pricing = MODEL_PRICING_PER_1K.get(model)
    if pricing is None:
        # Unknown model: fall back to the most expensive known tier so costs
        # are never silently undercounted.
        pricing = max(MODEL_PRICING_PER_1K.values(), key=lambda p: p["input"] + p["output"])
        logger.warning("No pricing entry for model=%s, using conservative fallback", model)
    cost = (prompt_tokens / 1000) * pricing["input"] + (completion_tokens / 1000) * pricing["output"]
    return round(cost, 6)


def record_llm_usage(run_id: str, node_name: str, model: str, usage: dict) -> dict:
    """usage: dict with prompt_tokens/completion_tokens (OpenAI response.usage shape).

    Returns a small summary dict {cost_usd, prompt_tokens, completion_tokens}
    that nodes merge into state["token_usage"] for the run-level rollup.
    """
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    cost = compute_cost_usd(model, prompt_tokens, completion_tokens)

    log_llm_call(run_id, node_name, model, prompt_tokens, completion_tokens, cost)
    logger.info(
        "llm_call node=%s model=%s prompt_tokens=%d completion_tokens=%d cost_usd=%.5f",
        node_name, model, prompt_tokens, completion_tokens, cost,
    )
    return {"cost_usd": cost, "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
