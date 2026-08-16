"""
Thin wrapper around the OpenAI client that (a) picks primary vs. cheap model
deliberately per call site, (b) records token usage/cost via cost_tracker,
and (c) returns deterministic canned completions in DEMO_MODE so the full
graph can run end-to-end with zero API spend for testing/demoing.

Model choice discipline (this is a deliberate cost/quality tradeoff, not an
oversight):
- PRIMARY_MODEL (gpt-4o): planning, verification judging, final synthesis —
  anywhere reasoning quality directly affects the deliverable's correctness.
- CHEAP_MODEL (gpt-4o-mini): per-source summarization before synthesis —
  high volume, low reasoning-depth task where a mini model is indistinguishable
  in output quality but ~12x cheaper.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from src.config import settings
from src.cost_tracker import record_llm_usage
from src.retry import ToolError, with_retries

logger = logging.getLogger("marketpulse.llm")

_client = None


def _get_client():
    global _client
    if _client is None:
        from openai import OpenAI

        _client = OpenAI(api_key=settings.openai_api_key)
    return _client


@with_retries(max_attempts=3)
def _chat_completion(model: str, messages: list[dict], **kwargs) -> Any:
    client = _get_client()
    return client.chat.completions.create(model=model, messages=messages, **kwargs)


def call_llm(
    run_id: str,
    node_name: str,
    messages: list[dict],
    model: str | None = None,
    temperature: float = 0.2,
    response_format_json: bool = False,
    demo_response: str = "",
) -> str:
    """Central call site for every LLM invocation in the graph.

    Returns the text content of the completion. Records cost/usage against
    `run_id`/`node_name` for the reliability report. `demo_response` is the
    fixture text returned when settings.demo_mode is True.
    """
    model = model or settings.primary_model

    if settings.demo_mode:
        logger.info("DEMO_MODE call_llm node=%s model=%s", node_name, model)
        # Simulate realistic token accounting even in demo mode so the cost
        # report reflects representative (if synthetic) numbers.
        fake_usage = {
            "prompt_tokens": sum(len(m["content"]) for m in messages) // 4,
            "completion_tokens": len(demo_response) // 4,
        }
        record_llm_usage(run_id, node_name, model, fake_usage)
        return demo_response

    try:
        kwargs = {"temperature": temperature}
        if response_format_json:
            kwargs["response_format"] = {"type": "json_object"}
        completion = _chat_completion(model, messages, **kwargs)
        usage = completion.usage.model_dump() if completion.usage else {}
        record_llm_usage(run_id, node_name, model, usage)
        return completion.choices[0].message.content or ""
    except Exception as exc:  # noqa: BLE001
        logger.error("call_llm failed node=%s model=%s: %s", node_name, model, exc)
        raise ToolError(f"call_llm failed: {exc}") from exc


def call_llm_json(run_id: str, node_name: str, messages: list[dict], model: str | None = None, demo_response: dict | None = None) -> dict:
    demo_str = json.dumps(demo_response) if demo_response is not None else "{}"
    raw = call_llm(run_id, node_name, messages, model=model, response_format_json=True, demo_response=demo_str)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        logger.error("call_llm_json: non-JSON response from node=%s: %r", node_name, raw[:300])
        return {}
