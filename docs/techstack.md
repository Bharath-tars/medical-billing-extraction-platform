# Tech Stack & Architecture Decisions

Why each technology was chosen, and the cross-cutting decisions (architecture style, runtime
config, server-side secrets). Companion to [context.md](context.md); the binding spec is
[ASSIGNMENT.md](../ASSIGNMENT.md). Where this and a source doc disagree, the source doc wins.

> **Selection principle.** Each choice is judged against three business constraints, in order:
> **(1) does it keep the per-user isolation boundary enforceable in one place?** (a leak is a
> compliance incident); **(2) is it operable by a small team?** (fewer moving parts = fewer
> failure modes in production); **(3) does it keep the LLM behaviour ours to explain and tune?**
> (extraction quality is a product feature, not a vendor black box). The recurring pattern below
> — one Postgres as store *and* queue, a stateless API, a polling worker, no orchestration
> framework — falls out of optimising for those three rather than for maximum component count.

## TL;DR

| Layer | Choice | One-line reason |
|---|---|---|
| Architecture | Modular service-oriented (web, api, worker×N, one Postgres) — **not microservices** | RLS isolation must live in one DB; right-sized for the timeline. |
| Frontend | Next.js (App Router) + TypeScript | Required stack; RSC/route handlers keep secrets server-side. |
| UI | shadcn/ui + Tailwind | Functional, legible UI fast; matches the working-knowledge bar. |
| Auth | Better Auth (OIDC) from Next.js; 1h access / 7d refresh in httpOnly cookies | Required issuer; standard OIDC token rotation, tenant-aware. |
| API | Python 3.12 / FastAPI (async) | Provided stack; async fits IO-bound LLM + DB work. |
| Worker / queue | FastAPI-stack async **polling worker over the Postgres `jobs` table** (`FOR UPDATE SKIP LOCKED`) | No extra broker infra; the DB is already the source of truth and gives atomic claiming. |
| ORM / DB driver | SQLAlchemy 2.0 async + asyncpg | Async sessions; `SET LOCAL` per transaction for RLS. |
| Migrations | Alembic | Owns schema incl. RLS policies + the app DB role. |
| Database | Postgres 16 + Row-Level Security | Per-user isolation enforced in the DB, the primary axis. Source of truth + job queue. |
| LLM | OpenAI Agents SDK, `gpt-5.4` family | Required model family; SDK gives the tool loop, we own orchestration. |
| Config | pydantic-settings (backend) + runtime env (frontend) | Same image runs in any environment; no rebuilds per env. |
| Secrets | Server-side only | Secrets never enter the browser bundle. |

## 1. Architecture style — modular, not microservices

**Decision:** keep the Compose services the assignment mandates (`web`, `api`, `worker` ×2,
`postgres`) as **independently deployable processes that share one RLS-enabled Postgres**, with
clean internal layering (API → Service → DAO). This is service-oriented and horizontally
scalable where it matters (the worker), without being microservices.

**Why not full microservices:**
- **Isolation lives in one database.** RLS is the core grading axis and must be enforced in a
  single Postgres. Per-service databases would make the single isolation boundary
  unenforceable and the cross-user test impossible to satisfy cleanly.
- **Right-sized for the timeline.** The assignment rewards "a smaller system that fully works"
  over a sprawling one. Network hops, partial-failure handling, and eventual consistency are
  cost without benefit at this scope.
- **The one axis that needs independent scale — the worker — is already handled** via Compose
  `replicas`. No service split is required to scale extraction throughput.

**Seams for later (debrief prep, not built now):** the job queue and the worker pool are the
natural split points to move to a multi-worker / multi-region, workflow-based system. Identity
travels to a detached worker via the job's `user_id` + `SET LOCAL` (see
[rls-isolation skill](../.agents/skills/rls-isolation/SKILL.md) and design.md §9).

## 2. Frontend — Next.js (App Router) + TypeScript

Required by the assignment. The App Router lets the browser talk to **same-origin** server
code (Server Components, Route Handlers, Server Actions) that holds the session cookie and
proxies to the FastAPI API. Benefit: the client never needs the API URL or any secret baked
in, and the auth cookie stays `httpOnly`. UI is built with **shadcn/ui + Tailwind** — enough
to be clean, legible, and isolation-correct without over-investing in design.

## 3. Auth — Better Auth (OIDC) from the Next.js app

Required issuer. Better Auth owns session creation/validation and stores sessions in Postgres,
configured with **OpenID Connect** semantics:

- **Access token: 1 hour.** Short-lived; carries the authenticated user (and tenant) identity
  the FastAPI API validates and propagates into the DB session for RLS.
- **Refresh token: 7 days.** Rotated to mint new access tokens without re-login; revocable.
- **Cookies:** both tokens ride in `httpOnly`, `Secure`, `SameSite` cookies — never readable
  by client JS. The browser never sees a raw token in JS.
- **Tenant-aware identity:** each user maps to a tenant boundary (user = tenant for this
  submission), so the identity claim carries what RLS needs and the later tenant-level
  extension (debrief §9) is a policy change, not a re-plumb.

The FastAPI API learns the caller from the validated access token and propagates it into the
DB session for RLS (finalized in design.md §2).

## 4. Backend API + worker — FastAPI API, Postgres-polling worker

Provided FastAPI stack; async fits the workload (LLM + Postgres IO are IO-bound). Layering is
strict: routes → services → DAOs → `ContextManager.session()`; boundaries speak dicts, not ORM
instances (see [backend-architecture skill](../.agents/skills/backend-architecture/SKILL.md)).

**Worker — Postgres-polling loop (no external broker):**
- The worker ([worker.py](../backend/worker.py) →
  [app/worker/loop.py](../backend/app/worker/loop.py)) runs forever:
  `recover_stalled()` → `claim_next_job()` → `process_job(job_id)` → else sleep
  `WORKER_POLL_INTERVAL_SECONDS`. Two replicas run by default.
- **Atomic claiming** is the safeguard against two workers grabbing the same row — a single
  statement:
  ```sql
  UPDATE jobs SET status='processing', started_at=now()
  WHERE id = (
    SELECT id FROM jobs WHERE status='pending'
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
  )
  RETURNING *;
  ```
  `FOR UPDATE SKIP LOCKED` lets each worker skip rows another worker has locked; removing it
  lets two workers claim the same job.
- **Crash recovery:** `recover_stalled()` resets jobs stuck in `processing` past a timeout
  (`started_at` older than N minutes) back to `pending` so a crashed worker's job is retried.
  A `processing` job never silently reverts — only the recovery sweep moves it.
- **The Postgres `jobs` table is both the source of truth and the queue.** No Celery, no
  Redis/Valkey, no RabbitMQ — the assignment's concurrency requirement is met with the DB
  alone, which keeps the stack to one `docker compose up` and keeps claiming inside the same
  RLS-governed database.
- **Identity:** the worker connects as the RLS-subject app role and, before any write, sets
  the RLS identity from the claimed job's `user_id` (`SET LOCAL app.user_id`). See
  [rls-isolation skill](../.agents/skills/rls-isolation/SKILL.md).
- `ExtractionService.process_job` must **never raise** — it catches everything, writes
  failures to the job's `error` field, sets terminal status, and persists metrics, so the
  loop stays alive.

## 5. Database — Postgres 16 + RLS

Per-user isolation is enforced by RLS policies, not app-layer `WHERE`. Two roles: an
owner/migration role (Alembic only) and an **RLS-subject application role** the API and worker
connect as. Identity reaches policies via `SET LOCAL app.user_id` read by
`current_setting(...)`, scoped per transaction so it cannot leak across pooled connections.

## 6. Configuration & secrets strategy

### 6.1 Runtime config, not build-time args

**Decision:** configuration is read at **runtime**, not baked into build artifacts.

- **Frontend:** do **not** rely on `NEXT_PUBLIC_*` build-time inlining for environment-varying
  values. `NEXT_PUBLIC_*` is substituted into the client bundle at `next build`, which freezes
  the value into the image and ships it to the browser. Instead, read env via `process.env` at
  **request time on the server** (Route Handlers / Server Actions / Server Components). The
  browser calls same-origin server routes; the server knows `API_BASE_URL` etc. at runtime.
  Any genuinely-public value the client needs is delivered from a server endpoint at runtime,
  not inlined at build.
- **Backend:** [pydantic-settings](../backend/app/config/settings.py) reads env at process
  start; nothing is compiled into the image.
- **Docker:** values are injected via Compose `env_file` / `environment` at run time, so **one
  built image runs unchanged across dev/stage/prod** — no rebuild to change configuration.

**Why:** a single portable image, no secrets frozen into build output, and config changes
without rebuilds.

### 6.2 Secrets are server-side only

**Decision:** secrets (`OPENAI_API_KEY`, `BETTER_AUTH_SECRET`, DB credentials, the app DB
connection string) are loaded and used **only on the server** — the FastAPI backend and the
Next.js server runtime. They must **never**:
- be prefixed `NEXT_PUBLIC_` or otherwise inlined into the client bundle,
- be returned in an API response to the browser,
- appear in logs or error payloads sent to the client.

The browser holds only the `httpOnly` session cookie and talks to same-origin server routes;
all privileged calls (FastAPI, OpenAI, DB) happen server-side. `.env.example` documents every
variable and which side consumes it. This satisfies the OWASP "sensitive data exposure"
boundary and keeps the LLM key off the client.

## 7. Rejected alternatives (brief)

- **Microservices with per-service DBs** — breaks the single RLS isolation boundary; rejected.
- **Celery + external broker (Redis/Valkey/RabbitMQ) for the worker** — unnecessary infra for
  this scope. The assignment's Postgres `FOR UPDATE SKIP LOCKED` polling loop already gives
  safe atomic claiming inside the RLS-governed DB and keeps the stack to one `docker compose
  up`; rejected.
- **`NEXT_PUBLIC_*` for environment config** — bakes values into the bundle and forces a
  rebuild per environment; rejected in favor of server-side runtime config.
- **LLM orchestration frameworks** (LangChain, LlamaIndex, CrewAI, AutoGen) — disallowed and
  they hide the orchestration we must own; rejected.
- **`gpt-5.4-pro` / any `-pro` variant** — explicitly disallowed; rejected.

## 8. References

- The Twelve-Factor App — *Config* (runtime env, not build-time): https://12factor.net/config
- OWASP Top 10 A01:2021 — Broken Access Control: https://owasp.org/Top10/A01_2021-Broken_Access_Control/
- OWASP ASVS (verification standard for the auth/secrets requirements): https://owasp.org/www-project-application-security-verification-standard/
- PostgreSQL 16 — Row Security Policies: https://www.postgresql.org/docs/16/ddl-rowsecurity.html
- PostgreSQL 16 — `FOR UPDATE … SKIP LOCKED`: https://www.postgresql.org/docs/16/sql-select.html#SQL-FOR-UPDATE-SHARE
- Better Auth — sessions, JWT plugin, JWKS: https://www.better-auth.com/docs
- Next.js — App Router & runtime vs. build-time env: https://nextjs.org/docs/app/building-your-application/configuring/environment-variables
- FastAPI: https://fastapi.tiangolo.com/ · SQLAlchemy async: https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html
- OpenAI Agents SDK (Python): https://openai.github.io/openai-agents-python/
