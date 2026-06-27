import asyncio
import hashlib
import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse

from app.api.dependencies.auth import get_current_user_id, require_identity
from app.api.dependencies.container import get_container
from app.api.schema import SuccessResponse
from app.api.schema.job import JobModel
from app.config.settings import get_settings
from app.core.common.id.short_id import generate_id
from app.core.context_manager import identity_scope
from app.service.container import ServiceContainer

router = APIRouter()

_VALID_STATUSES = {"pending", "processing", "completed", "failed", "cancelled"}

# SSE tuning: how often the stream re-reads job status, and how many idle ticks between
# keep-alive heartbeats (≈ ticks × poll seconds).
_SSE_POLL_SECONDS = 1.5
_SSE_HEARTBEAT_TICKS = 10


def _envelope(row: dict) -> dict:
    """Shape a job DAO row into the public API job envelope (see docs/schema.md)."""
    result = row.get("result") or {}
    return {
        "job_id": row["id"],
        "status": row["status"],
        "stage": row.get("stage"),
        "progress": row.get("progress"),
        "pdf_filename": row["pdf_filename"],
        "pdf_path": row["pdf_path"],
        "records": result.get("records", []),
        "flagged": result.get("flagged", []),
        "created_at": row["created_at"],
        "completed_at": row["completed_at"],
        "token_usage": row["token_usage"],
        "cost_usd": row["cost_usd"],
        "processing_duration_seconds": row["processing_duration_seconds"],
        "retry_count": row["retry_count"],
        "error": row["error"],
    }


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_job(
    file: UploadFile = File(...),
    bypass_cache: bool = Query(
        default=False,
        description="Bypass per-user result caching and force a fresh extraction.",
    ),
    user_id: str = Depends(require_identity),
    container: ServiceContainer = Depends(get_container),
) -> SuccessResponse[JobModel]:
    """Upload a PDF and create a new extraction job owned by the caller.

    Saves the PDF to the shared mount volume, fingerprints its content (SHA-256), and creates
    a job. If the same user already has a completed extraction for identical content and
    caching is not bypassed, returns a new job in ``completed`` status reusing that result.
    """
    filename = file.filename or "upload.pdf"
    if not filename.lower().endswith(".pdf") and file.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF uploads are accepted.",
        )

    contents = await file.read()
    if not contents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty."
        )

    content_hash = hashlib.sha256(contents).hexdigest()

    settings = get_settings()
    mount = Path(settings.PDF_MOUNT_PATH)
    mount.mkdir(parents=True, exist_ok=True)
    stored_path = mount / f"{generate_id('pdf')}.pdf"
    stored_path.write_bytes(contents)

    job = await container.job_service.submit_job(
        user_id=user_id,
        pdf_filename=filename,
        pdf_path=str(stored_path),
        content_hash=content_hash,
        bypass_cache=bypass_cache,
    )
    return SuccessResponse(message="Job created", data=_envelope(job))


@router.get("/")
async def list_jobs(
    status: str | None = Query(default=None),
    user_id: str = Depends(require_identity),
    container: ServiceContainer = Depends(get_container),
) -> SuccessResponse[list[JobModel]]:
    """List the caller's jobs, optionally filtered by status, newest first."""
    if status is not None and status not in _VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Valid: {', '.join(sorted(_VALID_STATUSES))}",
        )
    jobs = await container.job_service.list_jobs(status=status)
    return SuccessResponse(message="Jobs", data=[_envelope(j) for j in jobs])


@router.get("/active")
async def get_active_jobs(
    user_id: str = Depends(require_identity),
    container: ServiceContainer = Depends(get_container),
) -> SuccessResponse[list[JobModel]]:
    """Return the caller's jobs currently being processed (live; never cached)."""
    jobs = await container.job_service.get_active_jobs()
    return SuccessResponse(message="Active jobs", data=[_envelope(j) for j in jobs])


@router.get("/events")
async def stream_job_events(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    container: ServiceContainer = Depends(get_container),
) -> StreamingResponse:
    """Server-Sent Events stream of the caller's job statuses and stages.

    Each event is a JSON object mapping ``job_id -> {"status", "stage"}`` for the caller's
    jobs, emitted only when something changes (with periodic ``: ping`` heartbeats in between).
    The browser opens a single EventSource; isolated leaf components subscribe to their own
    ``job_id`` slice, so a status change updates just that badge and never re-renders the list.

    Identity is resolved once at connect and re-applied via ``identity_scope`` around every DB
    read, so the stream stays RLS-scoped to the caller for its whole lifetime.
    """

    async def event_stream():
        last_payload: str | None = None
        idle_ticks = 0
        while True:
            if await request.is_disconnected():
                break
            try:
                with identity_scope(user_id):
                    rows = await container.job_service.list_job_status()
                snapshot = {
                    row["id"]: {
                        "status": row["status"],
                        "stage": row["stage"],
                        "progress": row["progress"],
                    }
                    for row in rows
                }
                payload = json.dumps(snapshot, separators=(",", ":"))
                if payload != last_payload:
                    last_payload = payload
                    idle_ticks = 0
                    yield f"data: {payload}\n\n"
                else:
                    idle_ticks += 1
                    if idle_ticks >= _SSE_HEARTBEAT_TICKS:
                        idle_ticks = 0
                        yield ": ping\n\n"
            except Exception:  # noqa: BLE001 — a transient read must not kill the stream
                yield ": error\n\n"
            await asyncio.sleep(_SSE_POLL_SECONDS)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            # Disable proxy buffering (e.g. nginx) so events flush immediately.
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{job_id}")
async def get_job(
    job_id: str,
    user_id: str = Depends(require_identity),
    container: ServiceContainer = Depends(get_container),
) -> SuccessResponse[JobModel]:
    """Return full detail for a single job the caller owns.

    A job owned by another user is indistinguishable from one that does not exist (404),
    because RLS makes it invisible and the service raises JobNotFoundException.
    """
    job = await container.job_service.get_job(job_id)
    return SuccessResponse(message="Job", data=_envelope(job))


@router.delete("/{job_id}")
async def cancel_job(
    job_id: str,
    user_id: str = Depends(require_identity),
    container: ServiceContainer = Depends(get_container),
) -> SuccessResponse[JobModel]:
    """Cancel a pending job before a worker picks it up.

    Returns 409 if the job is already processing, completed, failed, or cancelled.
    Returns 404 if the job does not exist or is not visible to the caller.
    """
    job = await container.job_service.cancel_job(job_id)
    return SuccessResponse(message="Job cancelled", data=_envelope(job))

