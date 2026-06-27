---
name: backend-architecture
description: 'Layering and coding conventions for the Python/FastAPI backend in this repo. USE WHEN adding or completing API routes, services, DAOs, ORM models, Pydantic schemas, the worker loop, the service container/DI, Alembic migrations, settings, exceptions, or backend tests. Enforces the API → Service → DAO → ContextManager(session) flow, dicts-not-ORM at boundaries, async-everywhere, and structured logging. Do NOT use for RLS policy/auth design (use rls-isolation) or agent/extraction logic (use extraction-agent).'
---

# Backend Architecture & Conventions

The backend lives under `backend/app/` (mounted at `/app` in the container). Python 3.12,
async everywhere, SQLAlchemy 2.0 async + asyncpg, FastAPI, pydantic-settings, structlog,
Alembic. Dependencies are managed with `uv` (see `backend/pyproject.toml`).

## The one true call flow

```
HTTP route (app/api/routes/*)  →  Service (app/service/*)  →  DAO (app/dao/pg/*)  →  ContextManager.session()
worker.py → app/worker/loop.py → Service → DAO → session
```

- **Routes** parse/validate input, call exactly one service, return a `SuccessResponse`
  envelope ([app/api/schema](../../../backend/app/api/schema/__init__.py)). No business logic,
  no SQL. Get the container via `Depends(get_container)`.
- **Services** ([app/service](../../../backend/app/service)) own business logic and status
  rules. They depend on a `ContextManager` and instantiate their DAO(s). They raise typed
  exceptions from [app/service/exceptions.py](../../../backend/app/service/exceptions.py).
- **DAOs** ([app/dao/pg](../../../backend/app/dao/pg)) own **all** SQL, extend
  [BasePgDAO](../../../backend/app/dao/base_pg_dao.py), and implement `_to_orm`, `_to_dto`,
  `_apply_filters`. No business rules in DAOs.
- **ContextManager** ([app/core/context_manager.py](../../../backend/app/core/context_manager.py))
  yields the async session; `session()` commits on clean exit, rolls back on exception.

## Hard rules

- **Boundaries speak dicts, never ORM instances.** DAOs return `dict` / `list[dict]` via
  `_to_dto`. Never leak a SQLAlchemy model out of the DAO layer.
- **All DB access goes through `self.context_manager.session()`** — never create engines or
  sessions ad hoc.
- **Everything is `async def`.** Use `await` on all DB/IO. No blocking calls in the loop.
- **No global mutable state.** Dependencies flow through the `ServiceContainer`
  ([app/service/container.py](../../../backend/app/service/container.py)), created once on
  `app.state` in the lifespan and lazily caching each service.
- **Status-transition rules live in the service, not the DAO.** The DAO does the atomic
  write; the service decides whether it is allowed and raises on violation.
- **Errors are typed.** Add/extend subclasses of `BaseServiceException` with an
  `http_status`; the handler in [app/api/main.py](../../../backend/app/api/main.py) maps them
  to responses. Do not raise bare `HTTPException` from services.
- **Structured logging only:** `get_logger(__name__)` then `logger.info("event_name", key=…)`
  with snake_case event names ([app/core/common/logger.py](../../../backend/app/core/common/logger.py)).

## Completing a stub

Match the existing signature and docstring contract. Example chain for one operation:

1. `JobDAO.<method>` — write the SQL, convert with `_to_dto`, return a dict.
2. `JobService.<method>` — apply rules, call the DAO, translate "not found" into
   `JobNotFoundException`, etc.
3. Route — call the service, wrap in `SuccessResponse`.

Key stubs to implement: [job_dao.py](../../../backend/app/dao/pg/job_dao.py),
[job_service.py](../../../backend/app/service/job_service.py),
[extraction_service.py](../../../backend/app/service/extraction_service.py),
[routes/jobs.py](../../../backend/app/api/routes/jobs.py),
[worker/loop.py](../../../backend/app/worker/loop.py).

## Worker loop

[app/worker/loop.py](../../../backend/app/worker/loop.py) runs forever:
`recover_stalled()` → `claim_next_job()` (atomic — see rls-isolation + the concurrency note)
→ `process_job(job_id)` → else sleep `WORKER_POLL_INTERVAL_SECONDS`. It must **never crash
the loop**: catch exceptions, log, sleep, continue. `ExtractionService.process_job` must
never raise — it writes failures to the job's `error` field. Two replicas run by default.

## Jobs table & metrics

`Job` ORM: [app/dao/models/job.py](../../../backend/app/dao/models/job.py) (id, pdf_filename,
pdf_path, status, result JSONB, error, started_at, completed_at, created_at, updated_at).
Persist `token_usage`, `cost_usd`, `processing_duration_seconds` on the job. New columns
needed for this assignment (e.g. `user_id` owner, content fingerprint, retry count) go in via
a new Alembic migration — see rls-isolation for the ownership column + policies.

## Migrations

Alembic owns the schema. Add a revision under
[backend/alembic/versions](../../../backend/alembic/versions); the `api` container runs
`scripts/migrate.sh` (`alembic upgrade head`) before uvicorn. Keep migrations forward-only and
reversible where practical. RLS policies and the app DB role are created **in migrations**.

## Config

Settings come from [app/config/settings.py](../../../backend/app/config/settings.py)
(pydantic-settings, env-driven, `@lru_cache`). Add new env vars there and to `.env.example`.
The app/worker must read the **RLS-enforced** connection string (see `.env.example`
`APP_DB_CONNECTION_STRING`), not the migration/owner one.

## Tests

Cover core logic and at least one end-to-end job-lifecycle test including an unhappy path
(e.g. extraction failure → job `failed` with error, or cancel-after-processing → `409`).
