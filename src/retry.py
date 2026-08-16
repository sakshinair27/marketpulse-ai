"""
Shared retry/backoff policy for every external call (LLM, search API,
scraper, Slack/SMTP). Centralizing this means every tool gets the same
reliability behavior instead of ad-hoc try/excepts, and it's the piece
that turns "a script that calls an API" into "automation infrastructure":
transient failures (rate limits, timeouts, flaky endpoints) are absorbed
automatically, and only genuine failures bubble up to be logged and
reflected in the reliability report.
"""
from __future__ import annotations

import functools
import logging
from typing import Callable, TypeVar

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    before_sleep_log,
)

logger = logging.getLogger("marketpulse.retry")

T = TypeVar("T")


class ToolError(Exception):
    """Raised by tools on unrecoverable failure after retries are exhausted."""


def with_retries(max_attempts: int = 3, retry_on: tuple[type[Exception], ...] = (Exception,)):
    """Decorator applying exponential backoff retry to any tool/LLM call.

    Retries transient errors up to `max_attempts` times with exponential
    backoff (1s, 2s, 4s, capped at 10s), logging each retry attempt. On
    final failure it re-raises so the calling node can record it in
    state["errors"] and decide whether to degrade gracefully or halt.
    """

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @retry(
            stop=stop_after_attempt(max_attempts),
            wait=wait_exponential(multiplier=1, min=1, max=10),
            retry=retry_if_exception_type(retry_on),
            before_sleep=before_sleep_log(logger, logging.WARNING),
            reraise=True,
        )
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)

        return wrapper

    return decorator
