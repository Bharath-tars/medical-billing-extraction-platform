"""Shared pytest configuration and fixtures.

Required settings are defaulted here (before any app import) so unit tests never fail merely
constructing :class:`Settings`. The ``app_db`` fixture provides a database-backed
``ContextManager`` and skips when Postgres is not reachable, so the integration tests are a
no-op on a machine without the stack running.
"""
from __future__ import annotations

import os

os.environ.setdefault("OPENAI_API_KEY", "test-openai-key")
os.environ.setdefault(
    "POSTGRES_CONNECTION_STRING",
    "postgresql+asyncpg://billing:billing@localhost:5432/billing",
)
os.environ.setdefault(
    "APP_DB_CONNECTION_STRING",
    "postgresql+asyncpg://billing_app:billing_app@localhost:5432/billing",
)
os.environ.setdefault("ENVIRONMENT", "test")

import pytest
import pytest_asyncio

from app.config.settings import Settings
from app.core.context_manager import ContextManager


@pytest_asyncio.fixture
async def app_db():
    """A ``ContextManager`` bound to the RLS-subject ``billing_app`` role.

    Skips the test if a migrated Postgres (with the ``billing_app`` role and RLS policies) is
    not reachable, so DB-backed integration tests do not fail on machines without the stack.
    """
    cm = ContextManager(Settings())  # type: ignore[call-arg]
    await cm.initialize()
    if not await cm.health_check():
        await cm.close()
        pytest.skip("Postgres (billing_app role) not reachable; skipping DB integration test")
    try:
        yield cm
    finally:
        await cm.close()
