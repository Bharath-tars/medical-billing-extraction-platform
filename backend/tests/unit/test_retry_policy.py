"""Unit tests for the retry classification and backoff policy (no DB, no network)."""
from __future__ import annotations

import asyncio

from app.service.retry_policy import RetryPolicy


def _policy(max_retries: int = 3, base: float = 2.0, max_seconds: float = 300.0) -> RetryPolicy:
    return RetryPolicy(max_retries=max_retries, base_seconds=base, max_seconds=max_seconds)


class _RateLimitError(Exception):
    pass


class _HttpError(Exception):
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"http {status_code}")


def test_timeout_and_connection_errors_are_retryable():
    policy = _policy()
    assert policy.is_retryable(asyncio.TimeoutError())
    assert policy.is_retryable(TimeoutError())
    assert policy.is_retryable(ConnectionError())


def test_retryable_status_codes():
    policy = _policy()
    for code in (408, 409, 425, 429, 500, 502, 503, 504):
        assert policy.is_retryable(_HttpError(code)), code


def test_fatal_status_codes():
    policy = _policy()
    for code in (400, 401, 403, 404, 422):
        assert not policy.is_retryable(_HttpError(code)), code


def test_name_hint_marks_rate_limit_retryable():
    assert _policy().is_retryable(_RateLimitError("slow down"))


def test_value_error_is_fatal():
    assert not _policy().is_retryable(ValueError("corrupt pdf"))


def test_should_retry_respects_budget():
    policy = _policy(max_retries=2)
    transient = TimeoutError()
    assert policy.should_retry(transient, attempts_made=0)
    assert policy.should_retry(transient, attempts_made=1)
    assert not policy.should_retry(transient, attempts_made=2)  # budget exhausted
    assert not policy.should_retry(ValueError(), attempts_made=0)  # fatal regardless


def test_backoff_is_exponential_and_capped():
    policy = _policy(base=2.0, max_seconds=10.0)
    assert policy.backoff_seconds(1) == 2.0
    assert policy.backoff_seconds(2) == 4.0
    assert policy.backoff_seconds(3) == 8.0
    assert policy.backoff_seconds(4) == 10.0  # capped at max_seconds
