import asyncio

from app.config.settings import Settings, get_settings
from app.core.common.logger import get_logger
from app.core.context_manager import ContextManager, identity_scope
from app.service.container import ServiceContainer

logger = get_logger(__name__)


async def run() -> None:
    """Main worker loop. Runs indefinitely, polling Postgres for pending jobs.

    Each iteration recovers stalled jobs, claims the next pending job atomically, and processes
    it. Queue operations run under the worker identity; processing/result writes run under the
    job owner's identity so RLS holds for the detached worker. The loop never dies on a single
    job's error.
    """
    settings = get_settings()
    context_manager = ContextManager(settings)
    await context_manager.initialize()
    container = ServiceContainer(context_manager)

    logger.info("worker_started", poll_interval=settings.WORKER_POLL_INTERVAL_SECONDS)

    try:
        while True:
            try:
                await _process_one(container, settings)
            except Exception:
                logger.exception("worker_loop_error")
                await asyncio.sleep(settings.WORKER_POLL_INTERVAL_SECONDS)
    finally:
        await context_manager.close()


async def _process_one(container: ServiceContainer, settings: Settings) -> None:
    """Recover stalled jobs, claim the next one, and process it (or sleep if idle)."""
    # Cross-user system operations run under the worker identity.
    with identity_scope(is_worker=True):
        await container.job_service.recover_stalled()
        job = await container.job_service.claim_next_job()

    if job is None:
        await asyncio.sleep(settings.WORKER_POLL_INTERVAL_SECONDS)
        return

    logger.info("job_claimed", job_id=job["id"], user_id=job["user_id"])

    # Processing and result writes run under the job owner's identity.
    with identity_scope(job["user_id"]):
        await container.extraction_service.process_job(job["id"])

