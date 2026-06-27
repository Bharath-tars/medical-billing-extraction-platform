"""Unit tests for JobService lifecycle rules using an in-memory DAO (no DB)."""
from __future__ import annotations

import pytest

from app.service.exceptions import JobNotCancellableException, JobNotFoundException
from app.service.job_service import JobService
from tests.fakes import FakeJobDAO


def _service(dao: FakeJobDAO) -> JobService:
    # context_manager is unused once the DAO is swapped for the in-memory fake.
    service = JobService(None)  # type: ignore[arg-type]
    service.job_dao = dao  # type: ignore[assignment]
    return service


async def test_get_job_missing_raises_not_found():
    with pytest.raises(JobNotFoundException):
        await _service(FakeJobDAO()).get_job("nope")


async def test_submit_reuses_cached_result_on_hash_match():
    dao = FakeJobDAO(
        [
            {
                "id": "src",
                "user_id": "u1",
                "status": "completed",
                "content_hash": "h1",
                "result": {"records": [1]},
                "token_usage": {"total": 5},
                "cost_usd": 0.01,
                "processing_duration_seconds": 1.0,
            }
        ]
    )
    job = await _service(dao).submit_job(
        user_id="u1", pdf_filename="x.pdf", pdf_path="/tmp/x.pdf", content_hash="h1"
    )
    assert job["status"] == "completed"
    assert job["result"] == {"records": [1]}


async def test_submit_bypass_cache_creates_pending_job():
    dao = FakeJobDAO(
        [
            {
                "id": "src",
                "user_id": "u1",
                "status": "completed",
                "content_hash": "h1",
                "result": {"records": [1]},
            }
        ]
    )
    job = await _service(dao).submit_job(
        user_id="u1",
        pdf_filename="x.pdf",
        pdf_path="/tmp/x.pdf",
        content_hash="h1",
        bypass_cache=True,
    )
    assert job["status"] == "pending"


async def test_cancel_pending_job_succeeds():
    dao = FakeJobDAO([{"id": "j1", "user_id": "u1", "status": "pending"}])
    out = await _service(dao).cancel_job("j1")
    assert out["status"] == "cancelled"


async def test_cancel_non_pending_job_raises():
    dao = FakeJobDAO([{"id": "j1", "user_id": "u1", "status": "processing"}])
    with pytest.raises(JobNotCancellableException):
        await _service(dao).cancel_job("j1")


async def test_list_filters_by_status():
    dao = FakeJobDAO(
        [
            {"id": "a", "user_id": "u1", "status": "pending"},
            {"id": "b", "user_id": "u1", "status": "completed"},
        ]
    )
    completed = await _service(dao).list_jobs(status="completed")
    assert [j["id"] for j in completed] == ["b"]
