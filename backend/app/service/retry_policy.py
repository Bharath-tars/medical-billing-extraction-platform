"""Retry policy for the extraction worker.

Decides whether a failed job should be retried and computes exponential backoff. Transient
failures (timeouts, rate limits, intermittent upstream/API errors) are retryable up to a
bounded count; everything else is fatal. Classification is by exception type/name and any
HTTP-ish status code, so there is no hard dependency on the OpenAI SDK's concrete error
classes.
"""
from __future__ import annotations

import asyncio


class RetryPolicy:
    """Classifies failures and schedules retries with exponential backoff."""

    _RETRYABLE_NAME_HINTS = (
        "timeout",
        "ratelimit",
        "apiconnection",
        "connectionerror",
        "internalservererror",
        "serviceunavailable",
        "badgateway",
        "temporarilyunavailable",
    )
    _RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}

    def __init__(
        self,
        *,
        max_retries: int,
        base_seconds: float,
        max_seconds: float = 300.0,
    ) -> None:
        self.max_retries = max(0, max_retries)
        self.base_seconds = max(0.0, base_seconds)
        self.max_seconds = max_seconds

    def is_retryable(self, exc: BaseException) -> bool:
        """True if the exception looks transient."""
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError, ConnectionError)):
            return True
        status = getattr(exc, "status_code", None)
        if status is None:
            status = getattr(exc, "status", None)
        if isinstance(status, int) and status in self._RETRYABLE_STATUS:
            return True
        name = type(exc).__name__.lower()
        return any(hint in name for hint in self._RETRYABLE_NAME_HINTS)

    def should_retry(self, exc: BaseException, attempts_made: int) -> bool:
        """True if there is retry budget left and the error is retryable."""
        return attempts_made < self.max_retries and self.is_retryable(exc)

    def backoff_seconds(self, attempt: int) -> float:
        """Backoff delay for the given 1-based upcoming attempt, capped at ``max_seconds``."""
        delay = self.base_seconds * (2 ** max(0, attempt - 1))
        return min(delay, self.max_seconds)
