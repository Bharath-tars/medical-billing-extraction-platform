"""Seed a demo account so a fresh stack shows real activity immediately.

Idempotent and non-fatal: creates the Better Auth user ``demo@billing.dev`` (so login works) and
a handful of completed/failed extraction jobs owned by it, from the committed fixtures in
``demo_fixtures/``. The fixtures are real, derived extraction output (not the git-ignored eval
PDFs/ground truth).

Two writes, two roles:
- The Better Auth ``user``/``account`` tables are written with the **owner/migration** role
  (``POSTGRES_CONNECTION_STRING``); the RLS-subject app role has no grants there.
- The ``jobs`` rows are written through the normal app path under ``identity_scope(demo)`` so the
  ``jobs_owner`` RLS policy applies and the demo jobs stay private to the demo user.

Run: ``python -m app.scripts.seed_demo`` (wired into the API entrypoint after migrations and into
``run.sh seed``).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg
from sqlalchemy import text

from app.config.settings import get_settings
from app.core.common.logger import get_logger
from app.core.context_manager import ContextManager, identity_scope

logger = get_logger(__name__)

DEMO_USER_ID = "demo-user"
DEMO_EMAIL = "demo@billing.dev"
DEMO_NAME = "Demo User"
DEMO_PASSWORD = "Demo1234!"  # surfaced on the login page; demo-only, no real data
FIXTURES_DIR = Path(__file__).parent / "demo_fixtures"

# scrypt params — must match frontend/lib/auth.ts (verified compatible with node verifyPassword).
_SCRYPT = dict(n=16384, r=8, p=1, dklen=64, maxmem=64 * 1024 * 1024)


def _scrypt_hash(password: str) -> str:
    """Return a Better-Auth-compatible ``saltHex:keyHex`` scrypt hash."""
    salt_hex = secrets.token_hex(16)
    pw = unicodedata.normalize("NFKC", password).encode("utf-8")
    key = hashlib.scrypt(pw, salt=salt_hex.encode("utf-8"), **_SCRYPT)
    return f"{salt_hex}:{key.hex()}"


def _asyncpg_dsn(sa_url: str) -> str:
    """SQLAlchemy DSN (postgresql+asyncpg://…) -> asyncpg DSN (postgresql://…)."""
    return sa_url.replace("+asyncpg", "", 1)


async def _seed_user(settings) -> bool:
    """Create the demo Better Auth user + credential account (owner role). Idempotent."""
    conn = await asyncpg.connect(_asyncpg_dsn(settings.POSTGRES_CONNECTION_STRING))
    try:
        existing = await conn.fetchval('SELECT id FROM "user" WHERE email = $1', DEMO_EMAIL)
        if existing:
            logger.info("seed_demo_user_exists", user_id=existing)
            return False
        now = datetime.now(timezone.utc)
        await conn.execute(
            'INSERT INTO "user"(id, name, email, "emailVerified", "createdAt", "updatedAt") '
            "VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (id) DO NOTHING",
            DEMO_USER_ID, DEMO_NAME, DEMO_EMAIL, True, now, now,
        )
        await conn.execute(
            'INSERT INTO account(id, "accountId", "providerId", "userId", password, '
            '"createdAt", "updatedAt") VALUES ($1, $2, $3, $4, $5, $6, $7) '
            "ON CONFLICT (id) DO NOTHING",
            f"{DEMO_USER_ID}-credential", DEMO_EMAIL, "credential", DEMO_USER_ID,
            _scrypt_hash(DEMO_PASSWORD), now, now,
        )
        logger.info("seed_demo_user_created", user_id=DEMO_USER_ID, email=DEMO_EMAIL)
        return True
    finally:
        await conn.close()


_INSERT_JOB = text(
    """
    INSERT INTO jobs (
        user_id, pdf_filename, pdf_path, content_hash, status, result, error,
        retry_count, token_usage, cost_usd, processing_duration_seconds,
        started_at, completed_at, created_at, updated_at
    ) VALUES (
        :user_id, :pdf_filename, :pdf_path, :content_hash, :status,
        CAST(:result AS jsonb), :error, 0,
        CAST(:token_usage AS jsonb), :cost_usd, :duration,
        :started_at, :completed_at, :created_at, :created_at
    )
    """
)


async def _seed_jobs(settings) -> int:
    """Insert the demo jobs under the demo identity so RLS owns them. Idempotent."""
    fixtures = sorted(FIXTURES_DIR.glob("*.json"))
    cm = ContextManager(settings)
    await cm.initialize()
    seeded = 0
    try:
        with identity_scope(DEMO_USER_ID):
            async with cm.session() as session:
                # RLS scopes this count to the demo user; skip if already seeded.
                existing = (await session.execute(text("SELECT count(*) FROM jobs"))).scalar()
                if existing:
                    logger.info("seed_demo_jobs_exist", count=existing)
                    return 0
                now = datetime.now(timezone.utc)
                for fx in fixtures:
                    d = json.loads(fx.read_text())
                    created = now - timedelta(days=d.get("created_days_ago", 0), minutes=seeded * 7)
                    dur = d.get("processing_duration_seconds")
                    completed = created + timedelta(seconds=dur or 0)
                    await session.execute(
                        _INSERT_JOB,
                        {
                            "user_id": DEMO_USER_ID,
                            "pdf_filename": d["pdf_filename"],
                            "pdf_path": f"{settings.PDF_MOUNT_PATH}/demo/{d['pdf_filename']}",
                            "content_hash": hashlib.sha256(d["pdf_filename"].encode()).hexdigest(),
                            "status": d["status"],
                            "result": json.dumps(d.get("result") or {"records": [], "flagged": []}),
                            "error": d.get("error"),
                            "token_usage": json.dumps(d["token_usage"]) if d.get("token_usage") else None,
                            "cost_usd": d.get("cost_usd"),
                            "duration": dur,
                            "started_at": created,
                            "completed_at": completed,
                            "created_at": created,
                        },
                    )
                    seeded += 1
        logger.info("seed_demo_jobs_created", count=seeded)
        return seeded
    finally:
        await cm.close()


async def seed_demo() -> None:
    settings = get_settings()
    await _seed_user(settings)
    await _seed_jobs(settings)


def main() -> None:
    try:
        asyncio.run(seed_demo())
    except Exception:  # noqa: BLE001 — seeding must never block startup
        logger.exception("seed_demo_failed")


if __name__ == "__main__":
    main()
