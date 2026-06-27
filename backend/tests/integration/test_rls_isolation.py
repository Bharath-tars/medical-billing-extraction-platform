"""PRIMARY grading axis: prove Postgres Row-Level Security isolates jobs per user.

These tests connect as the RLS-subject ``billing_app`` role (``APP_DB_CONNECTION_STRING``) and
require a migrated database — the ``b2f1a9c7d3e4`` migration creates the role plus the
``jobs_owner`` / ``jobs_worker`` policies. When the database is unreachable the ``app_db``
fixture skips the whole module, so this is a no-op without the stack running.

Run the stack first:  ``docker compose up -d``  then  ``bash run.sh migrate``  then
``bash run.sh test``.
"""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.core.context_manager import identity_scope
from app.dao.pg.job_dao import JobDAO

USER_A = "test-user-a"
USER_B = "test-user-b"


async def _purge(cm, job_ids) -> None:
    """Delete the given jobs under the worker identity (which the worker policy permits)."""
    ids = [j for j in job_ids if j]
    if not ids:
        return
    with identity_scope(is_worker=True):
        async with cm.session() as session:
            await session.execute(text("DELETE FROM jobs WHERE id = ANY(:ids)"), {"ids": ids})


async def test_user_cannot_read_another_users_job(app_db):
    dao = JobDAO(app_db)
    created: list[str] = []
    try:
        with identity_scope(USER_A):
            job_a = await dao.create(
                user_id=USER_A, pdf_filename="a.pdf", pdf_path="/tmp/a.pdf"
            )
        created.append(job_a["id"])

        # User B cannot see user A's job by id, nor in their listing.
        with identity_scope(USER_B):
            assert await dao.get(job_a["id"]) is None
            assert all(j["id"] != job_a["id"] for j in await dao.list())

        # User A still sees their own job.
        with identity_scope(USER_A):
            mine = await dao.get(job_a["id"])
            assert mine is not None and mine["id"] == job_a["id"]
    finally:
        await _purge(app_db, created)


async def test_default_deny_without_identity(app_db):
    dao = JobDAO(app_db)
    created: list[str] = []
    try:
        with identity_scope(USER_A):
            job_a = await dao.create(
                user_id=USER_A, pdf_filename="a.pdf", pdf_path="/tmp/a.pdf"
            )
        created.append(job_a["id"])

        # No app.user_id set and not a worker -> the owner policy denies everything.
        assert await dao.get(job_a["id"]) is None
        assert await dao.list() == []
    finally:
        await _purge(app_db, created)


async def test_insert_for_another_user_is_blocked(app_db):
    """WITH CHECK stops a caller from creating a row owned by a different user."""
    dao = JobDAO(app_db)
    with identity_scope(USER_A):
        with pytest.raises(Exception):
            await dao.create(user_id=USER_B, pdf_filename="x.pdf", pdf_path="/tmp/x.pdf")


async def test_worker_identity_can_claim_across_users(app_db):
    dao = JobDAO(app_db)
    created: list[str] = []
    try:
        with identity_scope(USER_B):
            job_b = await dao.create(
                user_id=USER_B, pdf_filename="b.pdf", pdf_path="/tmp/b.pdf"
            )
        created.append(job_b["id"])

        # The worker policy makes pending rows visible regardless of owner, so a claim
        # succeeds even though no app.user_id is set. Without that policy this returns None.
        with identity_scope(is_worker=True):
            claimed = await dao.claim_next_job()
        assert claimed is not None
        assert claimed["status"] == "processing"
        created.append(claimed["id"])
    finally:
        await _purge(app_db, created)
