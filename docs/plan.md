# Build Plan — Phased

Execution plan for implementing the platform. Phases are vertical-ish slices; complete in
order. Rationale lives in [techstack.md](techstack.md); conventions in the `.agents/skills`.
Status legend: ☐ todo · ◐ in progress · ☑ done.

## Phase 0 — Config & DB-role wiring  ☑
Foundation so the app runs as the RLS-subject role and migrations as the owner.
- [ ] `settings.py`: add `APP_DB_CONNECTION_STRING`, `OPENAI_MODEL` (gpt-5.4-mini default),
      retry/cache/auth knobs.
- [ ] `ContextManager`: connect at runtime via `APP_DB_CONNECTION_STRING`; alembic keeps
      `POSTGRES_CONNECTION_STRING`.
- [ ] Identity-aware `session()` that issues `set_config('app.user_id', …, is_local=true)`
      from a request/worker-scoped `ContextVar`.

## Phase 1 — M1: RLS isolation spine  ☑
The primary grading axis. Must pass the cross-user isolation test.
- [ ] ORM: add `user_id` (text, not null, indexed) to `Job`; add `fingerprint`,
      `retry_count`, `attempts` columns for later phases.
- [ ] Alembic migration: create the `billing_app` RLS-subject role + grants; add columns;
      `ENABLE`+`FORCE` RLS on `jobs`; owner-only `USING`/`WITH CHECK` policies on
      `current_setting('app.user_id')`; a narrow worker policy gated on `app.is_worker`.
- [ ] Auth (API side): pluggable dependency that turns a verified Better Auth/OIDC token into
      `user_id`, sets the `ContextVar`. (Dev fallback header until the frontend exists.)
- [ ] Isolation proof: a test that user A cannot read user B's job via the app role.

## Phase 2 — M2: Job lifecycle (DAO → Service → routes)  ☑
- [ ] `JobDAO`: `_to_orm`/`_to_dto`/`_apply_filters`, `create`, `get`, `list`, `get_active`,
      `update_status`, `cancel`, `claim_next_job` (`FOR UPDATE SKIP LOCKED`),
      `recover_stalled`, `find_cached_by_fingerprint`.
- [ ] `JobService`: create/get/list/active/cancel with status rules + typed exceptions.
- [ ] `routes/jobs.py`: POST (save PDF to mount + fingerprint + cache check + bypass flag),
      GET list (`?status=`), GET `/active`, GET `/{id}`, DELETE. Wrap in `SuccessResponse`.

## Phase 3 — M2: Worker + extraction pipeline  ☑
- [x] `worker/loop.py`: enable `recover_stalled` → `claim_next_job` → `process_job`.
- [x] `ExtractionService.process_job`: load PDF → `RunContext` → orchestrator → persist
      result/metrics/error under the job owner's identity. Never raises.
- [x] PDF → `Document/Page` (add `pypdf` dep; offline text extraction).
- [x] Extraction agent: factory + Jinja prompts + executor with structured
      `BillingRecord`/`FlaggedRecord` output; domain rules from the `extraction-agent` skill.
- [x] Metrics bridge: SDK `Usage` → `RunMetrics` → `token_usage`/`cost_usd`/`duration`.

## Phase 4 — M3: Reliability  ☑
- [x] Bounded retries + backoff; retryable vs fatal classification; `retry_count`
      (`RetryPolicy` + `next_attempt_at` column).
- [x] Crash recovery via `recover_stalled` timeout.
- [x] Content-based caching (SHA-256 of PDF bytes, per-user) + bypass flag.
- [x] `/jobs/active` always live.

## Phase 5 — M1/M4: Frontend + compose wiring  ☐
- [ ] Next.js (App Router) + Better Auth (OIDC, 1h/7d, httpOnly cookies); runtime config;
      server-side-only secrets.
- [ ] Protected dashboard: sign in, upload, job list w/ status, result view, flagged surfaced.
- [ ] Add `web` service to `docker-compose.yml`; wire identity from auth → API.

## Phase 6 — Tests, docs, submission  ☐
- [ ] Tests: DAO/service units, RLS isolation test, ≥1 e2e lifecycle test w/ unhappy path.
- [ ] `docs/design.md` (hand-written by candidate), root `AGENTS.md`, `.env.example` updates.
- [ ] Verify `docker compose up` clean end-to-end.

---
Currently executing: **Phase 5** (frontend + compose wiring). Phases 0–4 done; deps locked
(`uv.lock` includes `pypdf`), `.venv` provisioned, all backend modules import clean.
