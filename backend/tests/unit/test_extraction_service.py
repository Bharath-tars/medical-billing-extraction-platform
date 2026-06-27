"""Unit tests for ExtractionService reliability logic using fakes (no DB, no AI call).

Covers the three terminal outcomes of ``process_job``: success, fatal failure, and transient
failure (retry vs. give-up), proving the service never raises and routes through RetryPolicy.
"""
from __future__ import annotations

from app.service.extraction_service import ExtractionService
from app.service.retry_policy import RetryPolicy
from tests.fakes import FakeJobDAO, FakeLoader, FakeOrchestrator


def _service(dao, *, orchestrator, retry_policy=None) -> ExtractionService:
    service = ExtractionService(
        None,  # type: ignore[arg-type]  # context_manager unused; DAO is swapped below
        loader=FakeLoader(),
        orchestrator=orchestrator,
        retry_policy=retry_policy or RetryPolicy(max_retries=3, base_seconds=1.0),
    )
    service.job_dao = dao  # type: ignore[assignment]
    return service


def _pending_job(retry_count: int = 0) -> dict:
    return {
        "id": "j1",
        "user_id": "u1",
        "status": "processing",
        "pdf_path": "/tmp/x.pdf",
        "retry_count": retry_count,
    }


async def test_process_job_completes_and_writes_metrics():
    dao = FakeJobDAO([_pending_job()])
    await _service(dao, orchestrator=FakeOrchestrator()).process_job("j1")
    job = dao.jobs["j1"]
    assert job["status"] == "completed"
    assert job["result"]["records"]
    assert job["cost_usd"] is not None
    assert job["token_usage"]["total"] == 15


async def test_fatal_error_marks_job_failed():
    dao = FakeJobDAO([_pending_job()])
    await _service(dao, orchestrator=FakeOrchestrator(error=ValueError("corrupt"))).process_job(
        "j1"
    )
    assert dao.jobs["j1"]["status"] == "failed"
    assert "corrupt" in dao.jobs["j1"]["error"]


async def test_transient_error_requeues_with_backoff():
    dao = FakeJobDAO([_pending_job()])
    await _service(
        dao, orchestrator=FakeOrchestrator(error=TimeoutError("upstream slow"))
    ).process_job("j1")
    job = dao.jobs["j1"]
    assert job["status"] == "pending"
    assert job["retry_count"] == 1
    assert job["next_attempt_at"] is not None


async def test_transient_error_fails_when_budget_exhausted():
    dao = FakeJobDAO([_pending_job(retry_count=3)])
    await _service(
        dao,
        orchestrator=FakeOrchestrator(error=TimeoutError("upstream slow")),
        retry_policy=RetryPolicy(max_retries=3, base_seconds=1.0),
    ).process_job("j1")
    assert dao.jobs["j1"]["status"] == "failed"
    assert "after 3 retr" in dao.jobs["j1"]["error"]
