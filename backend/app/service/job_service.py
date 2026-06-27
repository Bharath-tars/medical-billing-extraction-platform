from app.config.settings import get_settings
from app.core.common.time import utc_now
from app.core.context_manager import ContextManager
from app.dao.pg.job_dao import JobDAO
from app.service.base_service import BaseService
from app.service.exceptions import JobNotCancellableException, JobNotFoundException


class JobService(BaseService):
    """Owns the job lifecycle: creation (with caching), status queries, and cancellation.

    All database access goes through JobDAO. This service does not interact
    with the AI layer — that is ExtractionService's responsibility.

    Callers run inside the authenticated user's identity (set by ``require_identity``), so
    every DAO call is RLS-scoped to that user automatically.
    """

    def __init__(self, context_manager: ContextManager) -> None:
        super().__init__(context_manager)
        self.job_dao = JobDAO(context_manager)
        self.settings = get_settings()

    async def submit_job(
        self,
        *,
        user_id: str,
        pdf_filename: str,
        pdf_path: str,
        content_hash: str | None = None,
        bypass_cache: bool = False,
    ) -> dict:
        """Create a job for an uploaded PDF.

        If caching is enabled, not bypassed, and the same user already has a completed
        extraction for identical content, record a new job in ``completed`` status reusing
        that result and metrics. Otherwise create a fresh ``pending`` job for the worker.
        """
        if self.settings.RESULT_CACHE_ENABLED and not bypass_cache and content_hash:
            cached = await self.job_dao.find_cached_by_fingerprint(content_hash)
            if cached is not None:
                self.logger.info(
                    "job_cache_hit",
                    user_id=user_id,
                    content_hash=content_hash,
                    source_job_id=cached["id"],
                )
                return await self.job_dao.create(
                    user_id=user_id,
                    pdf_filename=pdf_filename,
                    pdf_path=pdf_path,
                    content_hash=content_hash,
                    status="completed",
                    result=cached["result"],
                    token_usage=cached["token_usage"],
                    cost_usd=cached["cost_usd"],
                    processing_duration_seconds=cached["processing_duration_seconds"],
                    completed_at=utc_now(),
                )

        job = await self.job_dao.create(
            user_id=user_id,
            pdf_filename=pdf_filename,
            pdf_path=pdf_path,
            content_hash=content_hash,
        )
        self.logger.info("job_created", user_id=user_id, job_id=job["id"])
        return job

    async def get_job(self, job_id: str) -> dict:
        """Return a job by ID. Raises JobNotFoundException if not found / not visible."""
        job = await self.job_dao.get(job_id)
        if job is None:
            raise JobNotFoundException(job_id)
        return job

    async def list_jobs(self, status: str | None = None) -> list[dict]:
        """Return the caller's jobs ordered by created_at desc. Optionally filter by status."""
        return await self.job_dao.list(status=status)

    async def list_job_status(self) -> list[dict]:
        """Return a lightweight ``[{id, status, stage}]`` for the caller's jobs (SSE feed)."""
        return await self.job_dao.list_status()

    async def set_stage(self, job_id: str, stage: str) -> None:
        """Advance a job's live progress ``stage`` (worker-side, owner identity in context)."""
        await self.job_dao.update_stage(job_id, stage)

    async def get_active_jobs(self) -> list[dict]:
        """Return the caller's currently processing jobs, or an empty list."""
        return await self.job_dao.get_active()

    async def cancel_job(self, job_id: str) -> dict:
        """Cancel a pending job.

        Raises JobNotFoundException if the job does not exist / is not visible.
        Raises JobNotCancellableException if the job is not pending.
        Returns the updated job as a dict.
        """
        job = await self.job_dao.get(job_id)
        if job is None:
            raise JobNotFoundException(job_id)
        if job["status"] != "pending":
            raise JobNotCancellableException(job_id, job["status"])

        cancelled = await self.job_dao.cancel(job_id)
        if not cancelled:
            # A worker claimed it between our read and the cancel — report current status.
            current = await self.job_dao.get(job_id)
            raise JobNotCancellableException(
                job_id, current["status"] if current else "processing"
            )
        return await self.get_job(job_id)

    # --- Queue operations (worker) -------------------------------------------
    # Called by the worker inside ``identity_scope(is_worker=True)`` so the worker RLS policy
    # makes pending/stalled rows visible. Result writes happen later under the owner identity.

    async def recover_stalled(self, timeout_minutes: int | None = None) -> int:
        """Reset jobs stuck in processing past the timeout back to pending."""
        minutes = timeout_minutes or self.settings.STALLED_JOB_TIMEOUT_MINUTES
        recovered = await self.job_dao.recover_stalled(minutes)
        if recovered:
            self.logger.info("jobs_recovered", count=recovered)
        return recovered

    async def claim_next_job(self) -> dict | None:
        """Atomically claim the next pending job, or None if the queue is empty."""
        return await self.job_dao.claim_next_job()

