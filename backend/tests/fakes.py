"""In-memory test doubles so service and reliability logic can be tested without a database
or any network/AI call. These duck-type the real collaborators (JobDAO, DocumentLoader,
ExtractionOrchestrator) — only the methods the services use are implemented.
"""
from __future__ import annotations

from typing import Any

from app.ai.orchestrator import OrchestratorResult
from app.ai.types import Document, Page


class FakeJobDAO:
    """Minimal in-memory stand-in for :class:`JobDAO`.

    Records every mutating call in ``calls`` so tests can assert behaviour, and keeps job rows
    as plain dicts keyed by id.
    """

    def __init__(self, jobs: list[dict] | None = None) -> None:
        self.jobs: dict[str, dict] = {j["id"]: dict(j) for j in (jobs or [])}
        self.calls: list[tuple] = []

    # --- reads ---------------------------------------------------------------
    async def get(self, job_id: str) -> dict | None:
        job = self.jobs.get(job_id)
        return dict(job) if job else None

    async def find_cached_by_fingerprint(self, content_hash: str) -> dict | None:
        for job in self.jobs.values():
            if job.get("content_hash") == content_hash and job.get("status") == "completed":
                return dict(job)
        return None

    async def list(self, status: str | None = None) -> list[dict]:
        return [
            dict(j)
            for j in self.jobs.values()
            if status is None or j.get("status") == status
        ]

    async def get_active(self) -> list[dict]:
        return await self.list(status="processing")

    # --- writes --------------------------------------------------------------
    async def create(self, **kwargs: Any) -> dict:
        job_id = kwargs.get("id") or f"job-{len(self.jobs) + 1}"
        job = {
            "id": job_id,
            "status": "pending",
            "retry_count": 0,
            "error": None,
            "result": None,
            "token_usage": None,
            "cost_usd": None,
            "processing_duration_seconds": None,
            "next_attempt_at": None,
            **kwargs,
        }
        self.jobs[job_id] = job
        self.calls.append(("create", job_id))
        return dict(job)

    async def update_status(self, job_id: str, status: str, **kwargs: Any) -> dict | None:
        job = self.jobs.get(job_id)
        if job is None:
            return None
        job["status"] = status
        job.update({k: v for k, v in kwargs.items() if v is not None})
        self.calls.append(("update_status", job_id, status))
        return dict(job)

    async def update_stage(self, job_id: str, stage: str) -> None:
        job = self.jobs.get(job_id)
        if job is None:
            return
        job["stage"] = stage
        self.calls.append(("update_stage", job_id, stage))

    async def update_progress(self, job_id: str, percent: int, message: str) -> None:
        job = self.jobs.get(job_id)
        if job is None:
            return
        job["progress"] = percent
        job["stage"] = message
        self.calls.append(("update_progress", job_id, percent))

    async def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if job and job.get("status") == "pending":
            job["status"] = "cancelled"
            self.calls.append(("cancel", job_id))
            return True
        return False

    async def requeue(
        self, job_id: str, *, retry_count: int, next_attempt_at: Any, error: str | None = None
    ) -> dict | None:
        job = self.jobs.get(job_id)
        if job is None:
            return None
        job["status"] = "pending"
        job["retry_count"] = retry_count
        job["next_attempt_at"] = next_attempt_at
        if error is not None:
            job["error"] = error
        self.calls.append(("requeue", job_id, retry_count))
        return dict(job)


class FakeLoader:
    """``DocumentLoader`` stub returning a fixed one-page document."""

    def __init__(self, text: str = "ICD-10: A00  CPT: 99213  $100.00") -> None:
        self._text = text

    def load(self, path: str, doc_id: str) -> Document:
        return Document(
            doc_id=doc_id,
            num_pages=1,
            pages=[Page(page_num=1, page_content=self._text)],
        )


class FakeOrchestrator:
    """``ExtractionOrchestrator`` stub: returns a fixed result, or raises a preset error."""

    def __init__(
        self, *, result: OrchestratorResult | None = None, error: BaseException | None = None
    ) -> None:
        self._result = result
        self._error = error

    async def run(
        self, ctx: Any, *, model: str | None = None, progress: Any = None
    ) -> OrchestratorResult:
        if self._error is not None:
            raise self._error
        return self._result or OrchestratorResult(
            records=[{"code": "99213", "amount": 100.0}],
            flagged=[],
            token_usage={"input": 10, "output": 5, "total": 15},
            cost_usd=0.0001,
            processing_duration_seconds=0.01,
        )
