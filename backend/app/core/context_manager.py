import contextvars
from contextlib import asynccontextmanager, contextmanager
from typing import AsyncGenerator, Iterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings
from app.core.database.postgres import PostgresProvider

# Request/worker-scoped identity used to drive Postgres RLS. Set per HTTP request by the auth
# dependency, and per job by the worker. Read inside ContextManager.session() and applied as a
# transaction-local GUC, so it can never leak across pooled connections.
current_user_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "current_user_id", default=None
)
is_worker_var: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "is_worker", default=False
)


@contextmanager
def identity_scope(user_id: str | None = None, *, is_worker: bool = False) -> Iterator[None]:
    """Bind the RLS identity for the enclosed work.

    Use ``with identity_scope(uid): ...`` around awaited service calls. The values are read by
    ``ContextManager.session()`` and set as transaction-local settings.

    Args:
        user_id: The owning user's id, or None for unauthenticated/system paths.
        is_worker: True only for the worker's queue operations (claim/recover), which are
            inherently cross-user; never set this for result reads/writes.
    """
    t_user = current_user_id_var.set(user_id)
    t_worker = is_worker_var.set(is_worker)
    try:
        yield
    finally:
        current_user_id_var.reset(t_user)
        is_worker_var.reset(t_worker)


class ContextManager:
    """Owns the database connection lifecycle for the application.

    Created once at startup and stored on app.state.
    Pass into services and DAOs via dependency injection.
    Call initialize() before use and close() on shutdown.

    The API and worker connect as the RLS-subject application role
    (``APP_DB_CONNECTION_STRING``), never the owner/migration role.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._postgres: PostgresProvider | None = None

    async def initialize(self) -> None:
        """Create the database engine and session factory. Call once at startup."""
        self._postgres = PostgresProvider(
            connection_string=self._settings.APP_DB_CONNECTION_STRING,
            connection_settings={
                "pool_size": 5,
                "max_overflow": 10,
                "pool_timeout": 30,
                "pool_recycle": 1800,
                "pool_pre_ping": True,
                "echo": self._settings.ENVIRONMENT == "development",
            },
        )

    async def close(self) -> None:
        """Dispose the database engine. Call on shutdown."""
        if self._postgres:
            await self._postgres.close()
            self._postgres = None

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        """Yield a database session bound to the current RLS identity.

        The current user's id (and the worker flag) are read from context variables and
        applied as transaction-local settings via ``set_config(..., is_local => true)`` — so
        the identity is scoped to this one transaction and cannot leak across pooled
        connections. Commits on clean exit, rolls back on exception.
        """
        if self._postgres is None:
            raise RuntimeError("ContextManager not initialized. Call initialize() first.")
        user_id = current_user_id_var.get()
        is_worker = is_worker_var.get()
        async with await self._postgres.get_session() as session:
            try:
                if user_id is not None:
                    await session.execute(
                        text("SELECT set_config('app.user_id', :uid, true)"),
                        {"uid": user_id},
                    )
                if is_worker:
                    await session.execute(
                        text("SELECT set_config('app.is_worker', 'on', true)")
                    )
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def health_check(self) -> bool:
        """Check live database connectivity. Used by GET /health."""
        if self._postgres is None:
            return False
        return await self._postgres.health_check()
