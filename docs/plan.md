# Build Plan & Delivery Record — Phased

The platform was built as vertical slices, each end-to-end (frontend → auth → backend → DB).
This doc doubles as the delivery record: what each phase covered and its status. Rationale
lives in [techstack.md](techstack.md); conventions in the `.agents/skills`.
Status legend: ☐ todo · ◐ in progress · ☑ done.

## Phase 0 — Config & DB-role wiring  ☑
Foundation so the app runs as the RLS-subject role and migrations as the owner.
- ☑ `settings.py`: `APP_DB_CONNECTION_STRING`, `OPENAI_MODEL` (gpt-5.4-mini), retry/cache/auth knobs.
- ☑ `ContextManager`: runtime connection via `APP_DB_CONNECTION_STRING`; Alembic keeps `POSTGRES_CONNECTION_STRING`.
- ☑ Identity-aware `session()` issuing `set_config('app.user_id', …, is_local=true)` from a request/worker `ContextVar`.

## Phase 1 — M1: RLS isolation spine  ☑
The primary grading axis; passes the cross-user isolation test.
- ☑ ORM: `user_id` (not null, indexed) on `Job`; `content_hash`, `retry_count`, `next_attempt_at`.
- ☑ Migration: `billing_app` RLS-subject role + grants; `ENABLE`+`FORCE` RLS on `jobs`; owner `USING`/`WITH CHECK` on `current_setting('app.user_id')`; narrow worker policy gated on `app.is_worker`.
- ☑ Auth (API): Better Auth JWT verified against JWKS → `user_id` → `ContextVar` (dev `X-User-Id` fallback).
- ☑ Isolation proof: `tests/integration/test_rls_isolation.py` (API + raw-DB as the app role).

## Phase 2 — M2: Job lifecycle (DAO → Service → routes)  ☑
- ☑ `JobDAO`: `create`/`get`/`list`/`get_active`/`update_status`/`update_stage`/`cancel`/`claim_next_job` (`FOR UPDATE SKIP LOCKED`)/`recover_stalled`/`find_cached_by_fingerprint`.
- ☑ `JobService`: create/get/list/active/cancel with status rules + typed exceptions.
- ☑ `routes/jobs.py`: POST (save PDF + fingerprint + cache check + bypass), GET list (`?status=`), GET `/active`, GET `/events` (SSE), GET `/{id}`, DELETE (409 on non-pending). `SuccessResponse` envelope.

## Phase 3 — M2: Worker + extraction pipeline  ☑
- ☑ `worker/loop.py`: `recover_stalled` → `claim_next_job` → `process_job`.
- ☑ `ExtractionService.process_job`: PDF → `RunContext` → orchestrator → persist result/metrics/error under the owner identity; never raises.
- ☑ PDF → `Document/Page` via `pypdf` (offline text extraction).
- ☑ Extraction agent: factory + Jinja prompts + executor with structured `BillingRecord`/`FlaggedRecord` output.
- ☑ Metrics bridge: SDK `Usage` → `token_usage`/`cost_usd`/`processing_duration_seconds`.

## Phase 4 — M3: Reliability  ☑
- ☑ Bounded retries + exponential backoff; retryable-vs-fatal classification (`RetryPolicy` + `next_attempt_at`).
- ☑ Crash recovery via `recover_stalled` timeout.
- ☑ Content-based caching (SHA-256 of PDF bytes, per-user) + `?bypass_cache`.
- ☑ `/jobs/active` always live (never cached).

## Phase 5 — M1/M4: Frontend + compose wiring  ☑
- ☑ Next.js 15 (App Router) + Better Auth (JWT plugin, httpOnly cookies); runtime config; server-side-only secrets.
- ☑ Protected dashboard: sign in, upload, job list w/ status filter, job detail, flagged rows surfaced; SSE live status via a single `EventSource` + `useSyncExternalStore`.
- ☑ `web` service in `docker-compose.yml`; identity flows auth → API.

## Phase 6 — Tests, docs, submission  ☑
- ☑ Tests: unit (retry, job/extraction services, metrics, token verifier) + integration (RLS isolation, full lifecycle incl. unhappy paths).
- ☑ `docs/design.md`, root `AGENTS.md`, `.env.example`.
- ☑ Verified `docker compose up` and the native `setup.sh` path end-to-end; `/health` → `{"status":"ok","db":"ok"}`.

## Phase 7 — Post-M-set hardening: large-document extraction  ☑
Measured field-level accuracy against the 12 sample docs surfaced a scaling gap: a one-page-per-turn
reader under a 12-turn cap under-extracted long documents and hard-failed the two largest with
`MaxTurnsExceeded`.
- ☑ Batched `read_pages([...])` tool so the agent ingests ranges in one turn.
- ☑ `EXTRACTION_MAX_TURNS` setting (default 30, was a hardcoded 12).
- ☑ Prompt: explicit full-document **coverage** directive.
- ☑ Result: record recall on the large docs went from ~5–66% (and two 0% hard-fails) to 86–100%;
  see [design.md](design.md) §7 for the before/after table.
