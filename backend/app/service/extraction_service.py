from datetime import timedelta

from app.ai.context import RunContext
from app.ai.loaders.pdf_loader import DocumentLoader, PdfDocumentLoader
from app.ai.orchestrator import ExtractionOrchestrator
from app.config.settings import get_settings
from app.core.common.time import utc_now
from app.core.context_manager import ContextManager
from app.dao.pg.job_dao import JobDAO
from app.service.base_service import BaseService
from app.service.retry_policy import RetryPolicy


class ExtractionService(BaseService):
    """Owns the extraction pipeline for a single job.

    Called by the worker loop with a job_id. Responsible for:
    - Loading the PDF from the mounted volume
    - Building RunContext and running ExtractionOrchestrator
    - Writing the extraction result or error back to the job record

    Runs under the job owner's identity (set by the worker via ``identity_scope``), so result
    writes are RLS-scoped to the owner. Never raises — all exceptions are caught and written
    to the job's error field so the worker loop stays alive. Collaborators are injectable.
    """

    def __init__(
        self,
        context_manager: ContextManager,
        *,
        loader: DocumentLoader | None = None,
        orchestrator: ExtractionOrchestrator | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        super().__init__(context_manager)
        self.job_dao = JobDAO(context_manager)
        self.settings = get_settings()
        self._loader: DocumentLoader = loader or self._default_loader()
        self._orchestrator = orchestrator or ExtractionOrchestrator()
        self._retry_policy = retry_policy or RetryPolicy(
            max_retries=self.settings.MAX_RETRIES,
            base_seconds=self.settings.RETRY_BACKOFF_BASE_SECONDS,
        )

    def _default_loader(self) -> DocumentLoader:
        """The pypdf loader, with a vision-OCR fallback for scanned pages when enabled."""
        if not self.settings.OCR_ENABLED:
            return PdfDocumentLoader()
        from app.ai.loaders.vision_ocr import VisionOcr

        ocr = VisionOcr(model=self.settings.OPENAI_MODEL)
        return PdfDocumentLoader(ocr=ocr.ocr_page, max_ocr_pages=self.settings.OCR_MAX_PAGES)

    async def process_job(self, job_id: str) -> None:
        """Run the full extraction pipeline for a job. Must never raise."""
        try:
            job = await self.job_dao.get(job_id)
            if job is None:
                self.logger.warning("process_job_missing", job_id=job_id)
                return

            # Live progress sink: the orchestrator/agent stream (percent, message) here as they
            # work, and update_progress writes them to the job row for the SSE feed. Runs under
            # the owner identity already set by the worker, so RLS owns the writes.
            async def report(percent: int, message: str) -> None:
                await self.job_dao.update_progress(job_id, percent, message)

            await report(3, "Starting extraction")
            await report(8, "Loading PDF")
            document = self._loader.load(job["pdf_path"], doc_id=job_id)

            result = await self._orchestrator.run(
                RunContext(document=document),
                model=self.settings.OPENAI_MODEL,
                progress=report,
            )

            await self.job_dao.update_status(
                job_id,
                "completed",
                stage="completed",
                progress=100,
                result={"records": result.records, "flagged": result.flagged},
                token_usage=result.token_usage,
                cost_usd=result.cost_usd,
                processing_duration_seconds=result.processing_duration_seconds,
                completed_at=utc_now(),
            )
            self.logger.info(
                "process_job_completed",
                job_id=job_id,
                records=len(result.records),
                flagged=len(result.flagged),
                cost_usd=result.cost_usd,
            )
        except Exception as exc:  # noqa: BLE001 — loop must stay alive
            self.logger.exception("process_job_failed", job_id=job_id)
            await self._handle_failure(job_id, exc)

    async def _handle_failure(self, job_id: str, exc: Exception) -> None:
        """Retry transient failures with backoff; otherwise mark the job failed."""
        job = await self.job_dao.get(job_id)
        attempts_made = job["retry_count"] if job else 0

        if self._retry_policy.should_retry(exc, attempts_made):
            next_attempt = attempts_made + 1
            delay = self._retry_policy.backoff_seconds(next_attempt)
            await self.job_dao.update_stage(job_id, "retrying")
            await self.job_dao.requeue(
                job_id,
                retry_count=next_attempt,
                next_attempt_at=utc_now() + timedelta(seconds=delay),
                error=(
                    f"retry {next_attempt}/{self._retry_policy.max_retries} "
                    f"scheduled in {delay:.1f}s: {exc}"
                ),
            )
            self.logger.info(
                "process_job_retry_scheduled",
                job_id=job_id,
                attempt=next_attempt,
                delay_seconds=delay,
            )
            return

        reason = str(exc)
        if attempts_made:
            plural = "y" if attempts_made == 1 else "ies"
            reason = f"failed after {attempts_made} retr{plural}: {reason}"
        await self._write_failure(job_id, reason)

    async def _write_failure(self, job_id: str, reason: str) -> None:
        """Mark the job failed with an error message; swallow secondary write errors."""
        try:
            await self.job_dao.update_status(
                job_id, "failed", stage="failed", error=reason, completed_at=utc_now()
            )
        except Exception:  # noqa: BLE001
            self.logger.exception("process_job_failure_write_error", job_id=job_id)

