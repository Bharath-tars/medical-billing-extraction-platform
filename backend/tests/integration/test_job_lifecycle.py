"""End-to-end job lifecycle against a real database (skipped if Postgres is unavailable).

Exercises the worker path — create -> process — under the owner identity, plus the unhappy
retry/fail branches, using fake AI collaborators so no OpenAI call is made. Requires a
migrated database; see the module docstring in ``test_rls_isolation.py``.
"""
from __future__ import annotations

from sqlalchemy import text

from app.core.context_manager import identity_scope
from app.dao.pg.job_dao import JobDAO
from app.service.extraction_service import ExtractionService
from app.service.retry_policy import RetryPolicy
from tests.fakes import FakeLoader, FakeOrchestrator

USER = "test-e2e-user"


async def _purge(cm, job_ids) -> None:
    ids = [j for j in job_ids if j]
    if not ids:
        return
    with identity_scope(is_worker=True):
        async with cm.session() as session:
            await session.execute(text("DELETE FROM jobs WHERE id = ANY(:ids)"), {"ids": ids})


async def test_happy_path_completes(app_db):
    dao = JobDAO(app_db)
    service = ExtractionService(app_db, loader=FakeLoader(), orchestrator=FakeOrchestrator())
    created: list[str] = []
    try:
        with identity_scope(USER):
            job = await dao.create(user_id=USER, pdf_filename="x.pdf", pdf_path="/tmp/x.pdf")
            created.append(job["id"])
            await service.process_job(job["id"])
            done = await dao.get(job["id"])
        assert done is not None
        assert done["status"] == "completed"
        assert done["result"]["records"]
        assert done["cost_usd"] is not None
    finally:
        await _purge(app_db, created)


async def test_fatal_error_marks_failed(app_db):
    dao = JobDAO(app_db)
    service = ExtractionService(
        app_db,
        loader=FakeLoader(),
        orchestrator=FakeOrchestrator(error=ValueError("corrupt pdf")),
        retry_policy=RetryPolicy(max_retries=3, base_seconds=1.0),
    )
    created: list[str] = []
    try:
        with identity_scope(USER):
            job = await dao.create(user_id=USER, pdf_filename="x.pdf", pdf_path="/tmp/x.pdf")
            created.append(job["id"])
            await service.process_job(job["id"])
            done = await dao.get(job["id"])
        assert done is not None
        assert done["status"] == "failed"
        assert "corrupt pdf" in done["error"]
    finally:
        await _purge(app_db, created)


async def test_transient_error_requeues_with_backoff(app_db):
    dao = JobDAO(app_db)
    service = ExtractionService(
        app_db,
        loader=FakeLoader(),
        orchestrator=FakeOrchestrator(error=TimeoutError("upstream slow")),
        retry_policy=RetryPolicy(max_retries=3, base_seconds=1.0),
    )
    created: list[str] = []
    try:
        with identity_scope(USER):
            job = await dao.create(user_id=USER, pdf_filename="x.pdf", pdf_path="/tmp/x.pdf")
            created.append(job["id"])
            await service.process_job(job["id"])
            requeued = await dao.get(job["id"])
        assert requeued is not None
        assert requeued["status"] == "pending"
        assert requeued["retry_count"] == 1
        assert requeued["next_attempt_at"] is not None
    finally:
        await _purge(app_db, created)
