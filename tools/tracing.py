"""
Tool: tracing
Optional Langfuse instrumentation. Same feature-flag-degrades-gracefully
pattern as tools/stance_classifier.py: when LANGFUSE_PUBLIC_KEY and
LANGFUSE_SECRET_KEY aren't both set (or the `langfuse` package isn't
installed), every function in this module is a silent no-op -- tracing
can never break, slow down meaningfully, or add a hard dependency to a
real pipeline run.

Integration points (see src/db.py, which is the single place every node
already reports start/finish and every LLM call already reports
cost/tokens -- this module is called from there, so no node file,
graph.py, llm_client.py, or cost_tracker.py needed to change):
  - start_run_trace / finish_run_trace: one Langfuse trace per run_id,
    hooked into src.db.start_run / finish_run.
  - start_node_span / end_node_span: one span per node execution, hooked
    into src.db.start_node / finish_node (the exact per-node timing the
    project already records locally in node_timings is mirrored here,
    not recomputed).
  - log_generation: one Langfuse generation per LLM call, hooked into
    src.db.log_llm_call (the exact cost/token numbers already computed
    by cost_tracker.py are mirrored here, not recomputed).
  - get_trace_url: used by tools/notifier.py to embed the trace link
    directly in the Slack approval message -- a reviewer can open the
    exact run's node-by-node trace without hunting for it in the
    Langfuse dashboard by hand.

Built against Langfuse Python SDK v3+ (the OTel-based client --
`get_client()` / `start_observation()` / `as_type=...`). The older v2
chain API (`Langfuse().trace().span().generation()`) is a different,
incompatible shape and is NOT what this module uses.
"""
from __future__ import annotations

import logging

from src.config import settings

logger = logging.getLogger("marketpulse.tools.tracing")

_client = None
_client_init_failed = False
# (run_id, node_name) -> Langfuse observation handle. "__run__" is the
# sentinel node_name for the run-level root span.
_spans: dict[tuple[str, str], object] = {}


def enabled() -> bool:
    return bool(settings.langfuse_public_key and settings.langfuse_secret_key)


def _get_client():
    """Lazily creates (and caches) the Langfuse client singleton. Returns
    None whenever tracing shouldn't run -- missing keys, missing package,
    or a prior init failure (cached so we don't retry on every call and
    spam the log)."""
    global _client, _client_init_failed
    if not enabled() or _client_init_failed:
        return None
    if _client is None:
        try:
            from langfuse import get_client  # optional dependency

            _client = get_client()
        except Exception as exc:  # noqa: BLE001 - tracing must never break a run
            logger.warning("tracing disabled: Langfuse client unavailable (%s)", exc)
            _client_init_failed = True
            return None
    return _client


def _trace_id_for(run_id: str) -> str | None:
    """Deterministic trace id derived from run_id, so any process (the
    graph run, or later the approval webhook server) can recompute the
    same trace id from run_id alone without persisting anything extra."""
    client = _get_client()
    if client is None:
        return None
    try:
        return client.create_trace_id(seed=run_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("tracing: create_trace_id failed for run_id=%s: %s", run_id, exc)
        return None


def start_run_trace(run_id: str, trigger: str, watchlist: list[str]) -> None:
    client = _get_client()
    trace_id = _trace_id_for(run_id)
    if client is None or trace_id is None:
        return
    try:
        root = client.start_observation(
            name="marketpulse_run",
            as_type="span",
            trace_context={"trace_id": trace_id},
            input={"trigger": trigger, "watchlist": watchlist, "runid": run_id},
        )
        _spans[(run_id, "__run__")] = root
    except Exception as exc:  # noqa: BLE001
        logger.warning("tracing: start_run_trace failed run_id=%s: %s", run_id, exc)


def finish_run_trace(run_id: str, status: str, error: str | None = None) -> None:
    client = _get_client()
    span = _spans.pop((run_id, "__run__"), None)
    if span is not None:
        try:
            span.update(output={"status": status, "error": error})
            span.end()
        except Exception as exc:  # noqa: BLE001
            logger.warning("tracing: finish_run_trace failed run_id=%s: %s", run_id, exc)
    if client is not None:
        try:
            client.flush()
        except Exception as exc:  # noqa: BLE001
            logger.warning("tracing: flush failed run_id=%s: %s", run_id, exc)


def start_node_span(run_id: str, node_name: str, attempt: int = 1) -> None:
    client = _get_client()
    trace_id = _trace_id_for(run_id)
    if client is None or trace_id is None:
        return
    try:
        span = client.start_observation(
            name=node_name,
            as_type="span",
            trace_context={"trace_id": trace_id},
            metadata={"attempt": attempt, "runid": run_id},
        )
        _spans[(run_id, node_name)] = span
    except Exception as exc:  # noqa: BLE001
        logger.warning("tracing: start_node_span failed node=%s: %s", node_name, exc)


def end_node_span(run_id: str, node_name: str, status: str, error: str | None = None) -> None:
    span = _spans.pop((run_id, node_name), None)
    if span is None:
        return
    try:
        span.update(output={"status": status, "error": error})
        span.end()
    except Exception as exc:  # noqa: BLE001
        logger.warning("tracing: end_node_span failed node=%s: %s", node_name, exc)


def log_generation(
    run_id: str, node_name: str, model: str, prompt_tokens: int, completion_tokens: int, cost_usd: float
) -> None:
    client = _get_client()
    trace_id = _trace_id_for(run_id)
    if client is None or trace_id is None:
        return
    try:
        gen = client.start_observation(
            name=f"{node_name}.llm_call",
            as_type="generation",
            trace_context={"trace_id": trace_id},
            model=model,
            metadata={"runid": run_id, "costusd": cost_usd},
        )
        gen.update(usage_details={"input_tokens": prompt_tokens, "output_tokens": completion_tokens})
        gen.end()
    except Exception as exc:  # noqa: BLE001
        logger.warning("tracing: log_generation failed node=%s: %s", node_name, exc)


def get_trace_url(run_id: str) -> str | None:
    """Dashboard URL for this run's trace, or None if tracing is
    disabled/unavailable. Tries the SDK's own helper first; falls back to
    constructing the URL directly since the helper's exact behavior can
    vary across Langfuse SDK/server versions."""
    client = _get_client()
    trace_id = _trace_id_for(run_id)
    if client is None or trace_id is None:
        return None
    try:
        url = client.get_trace_url(trace_id=trace_id)
        if url:
            return url
    except Exception as exc:  # noqa: BLE001
        logger.warning("tracing: get_trace_url failed run_id=%s: %s", run_id, exc)
    return f"{settings.langfuse_host}/trace/{trace_id}"
