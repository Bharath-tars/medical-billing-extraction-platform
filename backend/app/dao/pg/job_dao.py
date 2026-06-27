from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, text, update

from app.core.common.time import utc_now
from app.core.context_manager import ContextManager
from app.dao.base_pg_dao import BasePgDAO
from app.dao.models.job import Job


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class JobDAO(BasePgDAO[Job]):
    """Data access for the jobs table.

    All SQL lives here. No business logic — status transition rules belong in JobService.

    Identity / RLS: this DAO does not set the RLS identity itself. Callers establish it —
    the API via ``require_identity`` (owner), the worker via ``identity_scope`` (owner for
    writes, ``is_worker=True`` for claim/recover). Every ``context_manager.session()`` then
    applies the matching ``app.user_id`` / ``app.is_worker`` setting, so RLS scopes the rows.
    """

    def __init__(self, context_manager: ContextManager) -> None:
        super().__init__(context_manager, Job)

    def _to_orm(self, data: dict) -> Job:
        """Build a Job ORM instance from a plain dict."""
        return Job(
            user_id=data["user_id"],
            pdf_filename=data["pdf_filename"],
            pdf_path=data["pdf_path"],
            content_hash=data.get("content_hash"),
            status=data.get("status", "pending"),
            retry_count=data.get("retry_count", 0),
        )

    def _to_dto(self, orm: Job) -> dict:
        """Convert a Job ORM instance to a plain dict (datetimes as ISO strings)."""
        return {
            "id": orm.id,
            "user_id": orm.user_id,
            "pdf_filename": orm.pdf_filename,
            "pdf_path": orm.pdf_path,
            "content_hash": orm.content_hash,
            "status": orm.status,
            "stage": orm.stage,
            "progress": orm.progress,
            "result": orm.result,
            "error": orm.error,
            "retry_count": orm.retry_count,
            "token_usage": orm.token_usage,
            "cost_usd": orm.cost_usd,
            "processing_duration_seconds": orm.processing_duration_seconds,
            "next_attempt_at": _iso(orm.next_attempt_at),
            "started_at": _iso(orm.started_at),
            "completed_at": _iso(orm.completed_at),
            "created_at": _iso(orm.created_at),
            "updated_at": _iso(orm.updated_at),
        }

    def _apply_filters(self, query, filters: dict):
        """Apply optional status filter to a select query."""
        status = filters.get("status")
        if status:
            query = query.where(Job.status == status)
        return query

    async def create(
        self,
        *,
        user_id: str,
        pdf_filename: str,
        pdf_path: str,
        content_hash: str | None = None,
        status: str = "pending",
        result: dict | None = None,
        token_usage: dict | None = None,
        cost_usd: float | None = None,
        processing_duration_seconds: float | None = None,
        completed_at: datetime | None = None,
    ) -> dict:
        """Insert a new job. Returns the created job as a dict.

        Defaults create a ``pending`` job; a cache hit can pass ``status='completed'`` plus
        the reused result/metrics to record a completed job immediately.
        """
        async with self.context_manager.session() as session:
            job = Job(
                user_id=user_id,
                pdf_filename=pdf_filename,
                pdf_path=pdf_path,
                content_hash=content_hash,
                status=status,
                retry_count=0,
                result=result,
                token_usage=token_usage,
                cost_usd=cost_usd,
                processing_duration_seconds=processing_duration_seconds,
                completed_at=completed_at,
                updated_at=utc_now(),
            )
            session.add(job)
            await session.flush()
            await session.refresh(job)
            return self._to_dto(job)

    async def get(self, job_id: str) -> dict | None:
        """Return a job by ID, or None if not found (or not visible to the caller)."""
        orm = await self._get_by_id(job_id)
        return self._to_dto(orm) if orm else None

    async def list(self, status: str | None = None) -> list[dict]:
        """Return the caller's jobs ordered by created_at desc. Optionally filter by status."""
        filters = {"status": status} if status else None
        orms = await self._get_all(
            filters=filters,
            order_by=Job.created_at.desc(),
            limit=500,
        )
        return [self._to_dto(o) for o in orms]

    async def get_active(self) -> list[dict]:
        """Return the caller's jobs currently in processing status."""
        return await self.list(status="processing")

    async def update_status(
        self,
        job_id: str,
        status: str,
        *,
        stage: str | None = None,
        progress: int | None = None,
        result: dict | None = None,
        error: str | None = None,
        token_usage: dict | None = None,
        cost_usd: float | None = None,
        processing_duration_seconds: float | None = None,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        retry_count: int | None = None,
    ) -> dict | None:
        """Update job status and optionally write stage, result, error, metrics, or timestamps.

        Returns the updated job as a dict, or None if the job is not found / not visible.
        """
        async with self.context_manager.session() as session:
            orm = await session.get(Job, job_id)
            if orm is None:
                return None
            orm.status = status
            if stage is not None:
                orm.stage = stage
            if progress is not None:
                orm.progress = progress
            if result is not None:
                orm.result = result
            if error is not None:
                orm.error = error
            if token_usage is not None:
                orm.token_usage = token_usage
            if cost_usd is not None:
                orm.cost_usd = cost_usd
            if processing_duration_seconds is not None:
                orm.processing_duration_seconds = processing_duration_seconds
            if started_at is not None:
                orm.started_at = started_at
            if completed_at is not None:
                orm.completed_at = completed_at
            if retry_count is not None:
                orm.retry_count = retry_count
            orm.updated_at = utc_now()
            await session.flush()
            await session.refresh(orm)
            return self._to_dto(orm)

    async def update_stage(self, job_id: str, stage: str) -> None:
        """Set just the ``stage`` of a job (a lightweight progress write).

        Used by the worker to advance sub-step progress while a job is ``processing`` without
        rewriting the whole row. RLS scopes the update to the owner identity in context.
        """
        async with self.context_manager.session() as session:
            await session.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(stage=stage, updated_at=utc_now())
            )

    async def update_progress(self, job_id: str, percent: int, message: str) -> None:
        """Advance a job's numeric ``progress`` (0–100) and its ``stage`` message together.

        Called frequently from the extraction agent (per page read / phase) so the UI can show
        a live progress bar + activity. Lightweight: writes only progress/stage/updated_at. RLS
        scopes the update to the owner identity in context.
        """
        async with self.context_manager.session() as session:
            await session.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(
                    progress=max(0, min(100, percent)),
                    stage=message,
                    updated_at=utc_now(),
                )
            )

    async def list_status(self) -> list[dict]:
        """Return a lightweight ``[{id, status, stage, progress}]`` for the caller's jobs.

        RLS scopes the rows to the caller. Used by the SSE stream so the live-status feed
        stays cheap (no result/metrics payloads).
        """
        async with self.context_manager.session() as session:
            res = await session.execute(
                select(Job.id, Job.status, Job.stage, Job.progress)
                .order_by(Job.created_at.desc())
                .limit(500)
            )
            return [
                {"id": row.id, "status": row.status, "stage": row.stage, "progress": row.progress}
                for row in res.all()
            ]

    async def cancel(self, job_id: str) -> bool:
        """Set a pending job to cancelled. Returns True if a row was cancelled.

        No-op (returns False) if the job is not pending or not visible to the caller.
        """
        async with self.context_manager.session() as session:
            result = await session.execute(
                update(Job)
                .where(Job.id == job_id, Job.status == "pending")
                .values(status="cancelled", updated_at=utc_now())
            )
            return (result.rowcount or 0) > 0

    async def requeue(
        self,
        job_id: str,
        *,
        retry_count: int,
        next_attempt_at: datetime,
        error: str | None = None,
    ) -> dict | None:
        """Return a job to the pending queue for a later retry.

        Sets status back to ``pending``, clears ``started_at``, bumps ``retry_count``, and
        schedules ``next_attempt_at`` so the backoff window is respected by ``claim_next_job``.
        """
        async with self.context_manager.session() as session:
            orm = await session.get(Job, job_id)
            if orm is None:
                return None
            orm.status = "pending"
            orm.started_at = None
            orm.retry_count = retry_count
            orm.next_attempt_at = next_attempt_at
            if error is not None:
                orm.error = error
            orm.updated_at = utc_now()
            await session.flush()
            await session.refresh(orm)
            return self._to_dto(orm)

    async def claim_next_job(self) -> dict | None:
        """Atomically claim the next pending job for processing.

        ``FOR UPDATE SKIP LOCKED`` guarantees two concurrent workers never claim the same row:
        each transaction locks its candidate and skips rows already locked by another worker.
        Must be called within ``identity_scope(is_worker=True)`` so the worker RLS policy makes
        pending rows (across users) visible for claiming.

        Returns the claimed job (status already 'processing') or None if the queue is empty.
        """
        async with self.context_manager.session() as session:
            res = await session.execute(
                text(
                    """
                    UPDATE jobs
                    SET status = 'processing', started_at = now(), updated_at = now()
                    WHERE id = (
                        SELECT id FROM jobs
                        WHERE status = 'pending'
                          AND (next_attempt_at IS NULL OR next_attempt_at <= now())
                        ORDER BY created_at
                        FOR UPDATE SKIP LOCKED
                        LIMIT 1
                    )
                    RETURNING id;
                    """
                )
            )
            claimed_id = res.scalar_one_or_none()
            if claimed_id is None:
                return None
            orm = await session.get(Job, claimed_id)
            return self._to_dto(orm) if orm else None

    async def recover_stalled(self, timeout_minutes: int = 5) -> int:
        """Reset jobs stuck in processing back to pending. Returns the count recovered.

        A job is stalled if it is still 'processing' and its started_at is older than
        timeout_minutes — i.e. a worker claimed it then crashed before reaching a terminal
        state. Must be called within ``identity_scope(is_worker=True)``.
        """
        async with self.context_manager.session() as session:
            res = await session.execute(
                text(
                    """
                    UPDATE jobs
                    SET status = 'pending', started_at = NULL, updated_at = now()
                    WHERE status = 'processing'
                      AND started_at < now() - make_interval(mins => :mins)
                    """
                ),
                {"mins": timeout_minutes},
            )
            return res.rowcount or 0

    async def find_cached_by_fingerprint(self, content_hash: str) -> dict | None:
        """Return the caller's most recent completed job with this content hash, or None.

        RLS scopes the lookup to the caller, so a cache hit never crosses the user boundary.
        """
        async with self.context_manager.session() as session:
            res = await session.execute(
                select(Job)
                .where(Job.content_hash == content_hash, Job.status == "completed")
                .order_by(Job.completed_at.desc())
                .limit(1)
            )
            orm = res.scalar_one_or_none()
            return self._to_dto(orm) if orm else None

