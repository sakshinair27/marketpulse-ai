"""
Tests for tools/tracing.py. The thing that actually matters here isn't
"does Langfuse receive a span" (that needs a real network + real keys,
out of scope for CI) -- it's "can tracing never break a real pipeline
run," in both of its two failure-adjacent states: no keys configured at
all (the default, including in CI and the scheduled GitHub Actions run),
and keys configured but the optional `langfuse` package not installed.
"""
import importlib

from src.config import settings
from tools import tracing


def test_tracing_disabled_by_default():
    # LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are unset in tests (see
    # conftest.py) -- this must be the default, not an opt-out.
    assert tracing.enabled() is False


def test_tracing_functions_are_safe_noops_when_disabled():
    # None of these may raise, and none may require a running Langfuse
    # client or network access, since tracing is disabled.
    tracing.start_run_trace("run-1", "manual", ["Anthropic"])
    tracing.start_node_span("run-1", "planner")
    tracing.log_generation("run-1", "planner", "gpt-4o", 100, 50, 0.001)
    tracing.end_node_span("run-1", "planner", "success")
    tracing.finish_run_trace("run-1", "success")
    assert tracing.get_trace_url("run-1") is None


def test_tracing_degrades_cleanly_when_keys_set_but_package_missing():
    # Simulate "the user set real LANGFUSE_* keys but never ran
    # `pip install -r requirements-tracing.txt`" -- enabled() flips to
    # True, but importing `langfuse` may still fail depending on the
    # environment. This must log a warning and keep no-op'ing, never raise.
    object.__setattr__(settings, "langfuse_public_key", "pk-test-only")
    object.__setattr__(settings, "langfuse_secret_key", "sk-test-only")
    importlib.reload(tracing)  # clear cached _client / _client_init_failed state
    try:
        assert tracing.enabled() is True
        # Whether or not `langfuse` happens to be installed in this
        # environment, none of these may raise.
        tracing.start_run_trace("run-2", "manual", ["OpenAI"])
        tracing.start_node_span("run-2", "verify")
        tracing.log_generation("run-2", "verify", "gpt-4o-mini", 10, 5, 0.0001)
        tracing.end_node_span("run-2", "verify", "success")
        tracing.finish_run_trace("run-2", "success")
        tracing.get_trace_url("run-2")  # may be a real URL or None; must not raise
    finally:
        object.__setattr__(settings, "langfuse_public_key", "")
        object.__setattr__(settings, "langfuse_secret_key", "")
        importlib.reload(tracing)


def test_notify_approver_omits_trace_line_when_tracing_disabled(caplog):
    from tools.notifier import notify_approver

    object.__setattr__(settings, "slack_webhook_url", "")
    try:
        with caplog.at_level("WARNING"):
            notify_approver("run-3", "Some report preview text.", ["Anthropic", "OpenAI"])
        # Falls back to logging instead of posting (no webhook configured);
        # the logged text must not reference a trace link when tracing is off.
        logged_text = "\n".join(r.message for r in caplog.records)
        assert "View full trace" not in logged_text
    finally:
        pass
