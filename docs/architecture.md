# Architecture

Technical reference for the Medical Billing Extraction Platform — the components, how they
talk, and how per-user isolation is enforced end to end.

> **Why the architecture is shaped this way (business outcomes).** The product serves legal and
> insurance workflows where (1) a cross-client data leak is a confidentiality and compliance
> incident, not just a bug, and (2) a confidently wrong number can mis-state a damages claim.
> The two load-bearing decisions below — **database-enforced isolation** and an **explainable,
> uncertainty-aware extraction agent** — map directly onto those two risks. Everything else
> (a single Postgres as queue + store, a stateless API, a polling worker) is chosen to keep the
> system small enough to operate and reason about under those constraints.

> Companion docs: [techstack.md](techstack.md) (why each choice), [schema.md](schema.md) (data
> model), [domain.md](domain.md) (extraction rules), [frontend.md](frontend.md) (web app).
> [design.md](design.md) is the hand-written debrief document and the binding spec is
> [ASSIGNMENT.md](../ASSIGNMENT.md); where they disagree, the source doc wins.

---

## 1. System overview

Four cooperating processes share **one** Row-Level-Security-enabled Postgres:

| Process | Stack | Responsibility |
| --- | --- | --- |
| **web** | Next.js 15 (App Router, React 19) | UI, auth (Better Auth), mints the API JWT cookie. |
| **api** | Python 3.12 / FastAPI (async) | REST + SSE; verifies the JWT, propagates identity into the DB session. |
| **worker** ×N | Python async polling loop | Claims pending jobs, runs the extraction agent, writes results/metrics. |
| **postgres** | Postgres 16 + RLS | Single source of truth **and** the job queue. Per-user isolation lives here. |

```mermaid
graph LR
    B[Browser] -->|"same-origin: auth, /api/jwt-cookie"| W[Next.js web]
    B -->|"cross-origin REST + SSE (billing.jwt cookie)"| A[FastAPI api]
    W -->|JWKS published at /api/auth/jwks| A
    A -->|"app role + SET LOCAL app.user_id"| P[(Postgres 16 + RLS)]
    K[worker ×N] -->|"claim/recover (is_worker) · process (user_id)"| P
    A -->|OpenAI Agents SDK| O[OpenAI gpt-5.4-mini]
    K --> O
    W -. session/user tables .-> P
```

**Trust boundary:** the browser holds only an `httpOnly` Better Auth session cookie plus an
`httpOnly` API-token cookie (`billing.jwt`). All privileged work (FastAPI, OpenAI, DB) happens
server-side. The API and worker connect as a least-privilege **RLS-subject** DB role that can
never bypass the policies.

---

## 2. End-to-end flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant W as Next.js (web)
    participant A as FastAPI (api)
    participant DB as Postgres (RLS)
    participant K as Worker

    B->>W: sign up / sign in (email+password)
    W->>DB: Better Auth verifies (native scrypt), sets session cookie
    B->>W: GET /api/jwt-cookie
    W-->>B: Set-Cookie billing.jwt (EdDSA JWT, httpOnly, 1h)
    B->>A: POST /jobs/ (multipart PDF, cookie billing.jwt)
    A->>A: verify JWT vs JWKS → user_id
    A->>DB: SET LOCAL app.user_id; INSERT job (status=pending)
    A-->>B: { job_id, status: pending }
    K->>DB: (is_worker) claim job FOR UPDATE SKIP LOCKED → processing
    K->>K: pypdf load → gpt-5.4-mini extract (writes stage)
    K->>DB: (app.user_id=owner) write records/flagged + metrics → completed
    B->>A: GET /jobs/events (SSE)
    A-->>B: data: { job_id: { status, stage } }  (live)
```

---

## 3. Authentication, identity & RLS isolation (primary axis)

### 3.1 Who owns identity

- **Better Auth** (in the Next.js app) owns session creation/validation. Email/password with a
  **native `crypto.scrypt`** hasher (see [lib/auth.ts](../frontend/lib/auth.ts)); sessions are
  `httpOnly` cookies under the `billing.` prefix, stored in Postgres.
- The **FastAPI API** does **not** share a session table. Instead Better Auth's `jwt` plugin
  issues a short-lived **EdDSA JWT** (`sub` = user id) and publishes the public keys at
  `/api/auth/jwks`. The browser carries that JWT to the API in the `httpOnly` **`billing.jwt`**
  cookie (1-hour lifetime), falling back to an `Authorization: Bearer` header.
- The API verifies the JWT against the JWKS ([token.py](../backend/app/api/dependencies/token.py),
  PyJWT + `PyJWKClient`, `EdDSA`). It holds **no signing secret** — asymmetric verification only.
  Cookie name is `settings.AUTH_JWT_COOKIE_NAME` (`billing.jwt`), read in
  [auth.py](../backend/app/api/dependencies/auth.py).

The browser→web cookie mint and the browser→API call are detailed in [frontend.md](frontend.md) §3.

### 3.2 Propagating identity into the DB

`require_identity` resolves the verified `user_id` per request and binds it to a context
variable; the worker binds it per job. [ContextManager.session()](../backend/app/core/context_manager.py)
reads that contextvar and, **inside each transaction**, runs:

```sql
SELECT set_config('app.user_id', :uid, true);   -- is_local => true
-- worker queue ops additionally:
SELECT set_config('app.is_worker', 'on', true);
```

Because `set_config(..., true)` is **transaction-local**, the GUC is reset at COMMIT/ROLLBACK
and **cannot leak across pooled connections** — even though SQLAlchemy reuses physical
connections. No request ever sees another request's `app.user_id`.

### 3.3 RLS policies

Defined in migration
[b2f1a9c7d3e4](../backend/alembic/versions/b2f1a9c7d3e4_add_rls_and_ownership.py). The `jobs`
table has `ENABLE` + **`FORCE`** RLS (so even the table owner is subject to it):

- **`jobs_owner`** — `USING (user_id = current_setting('app.user_id', true))` and the same
  `WITH CHECK`. A row is readable/writable only by its owner. When the setting is unset it is
  `NULL` → the predicate is false → **default-deny**.
- **`jobs_worker`** — `USING (current_setting('app.is_worker', true) = 'on')`. Lets the
  inherently cross-user queue operations (claim/recover) see all pending rows, but **only**
  within statements that explicitly set `app.is_worker`. Result reads/writes never set it, so
  they stay owner-scoped.

### 3.4 DB roles

| Role | Used by | Privileges |
| --- | --- | --- |
| owner / migration | Alembic only (`POSTGRES_CONNECTION_STRING`) | owns schema, runs DDL |
| **`billing_app`** | API + worker (`APP_DB_CONNECTION_STRING`) | `CONNECT`, `USAGE`, DML on `jobs` only — **no ownership, no `BYPASSRLS`, no superuser** |

The app role is intentionally *not* the owner, so RLS always applies to it.

### 3.5 The worker's identity (the detached path)

The worker has no HTTP session. In [loop.py](../backend/app/worker/loop.py):

- `recover_stalled()` + `claim_next_job()` run under `identity_scope(is_worker=True)` →
  governed by `jobs_worker`.
- `process_job(job_id)` runs under `identity_scope(job["user_id"])` → all result reads/writes
  are governed by `jobs_owner` for **that job's owner**. The worker can never write a result
  under the wrong user.

### 3.6 The isolation guarantee

A request from user A can never read user B's rows even if an application `WHERE` clause is
wrong or missing: every `jobs` access is filtered by `jobs_owner` against the
transaction-local `app.user_id`, enforced by Postgres beneath the application.

---

## 4. Backend layering

Strict, one-directional layering (see
[backend-architecture skill](../.agents/skills/backend-architecture/SKILL.md)):

```
HTTP → API route → Service → DAO → ContextManager.session()  → Postgres
        (FastAPI)   (logic)  (SQL)  (RLS identity + tx)
```

- **Boundaries speak dicts, not ORM instances** — ORM objects never escape the DAO.
- **Async everywhere** (FastAPI + SQLAlchemy async + asyncpg).
- **Dependency injection** via a [ServiceContainer](../backend/app/service/container.py) built
  on the `ContextManager`, shared by both the API (`app.state`) and the worker.
- `ExtractionService.process_job` **never raises** — it catches everything, records the failure
  on the job, sets a terminal status, and persists metrics, so the worker loop stays alive.

---

## 5. Job queue, worker & reliability

### 5.1 Atomic claiming

The Postgres `jobs` table is the queue. Two workers never grab the same row because claiming is
a single statement using `FOR UPDATE SKIP LOCKED`:

```sql
UPDATE jobs SET status='processing', started_at=now()
WHERE id = (
  SELECT id FROM jobs
   WHERE status='pending' AND (next_attempt_at IS NULL OR next_attempt_at <= now())
   ORDER BY created_at
   FOR UPDATE SKIP LOCKED
   LIMIT 1
)
RETURNING *;
```

### 5.2 Crash recovery

`recover_stalled()` resets jobs stuck in `processing` whose `started_at` is older than
`STALLED_JOB_TIMEOUT_MINUTES` back to `pending`, so a crashed worker's job is re-claimed.

### 5.3 Status & stage transitions

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> processing: claim (worker)
    processing --> completed: success
    processing --> pending: retryable failure (next_attempt_at = now + backoff)
    processing --> failed: fatal / retries exhausted
    completed --> [*]
    failed --> [*]
```

`status` is the coarse lifecycle; **`stage`** is a free-text sub-step streamed for live UX:
`starting → loading_pdf → extracting → completed`, or `retrying` / `failed`
(written by [ExtractionService](../backend/app/service/extraction_service.py), labels in
[lib/stage.ts](../frontend/lib/stage.ts)).

### 5.4 Retry policy

[RetryPolicy](../backend/app/service/retry_policy.py) classifies failures by exception
type/name and HTTP-ish status (`408/409/425/429/5xx`, timeouts, connection errors) — transient
errors retry up to `MAX_RETRIES` with exponential backoff
(`base * 2^(attempt-1)`, capped). Everything else (e.g. a corrupt PDF → `startxref not found`)
is **fatal** and goes straight to `failed`. No hard dependency on the OpenAI SDK's error
classes.

### 5.5 Metrics & cost

Per job the worker persists `token_usage` (JSONB), `cost_usd`, and
`processing_duration_seconds` (see [metrics.py](../backend/app/ai/metrics.py)); token counts
come from the Agents SDK run and cost from per-model pricing.

### 5.6 Result caching

An upload is fingerprinted by `content_hash` (SHA-256 of the bytes). A new job for the **same
user** with an identical hash can reuse a prior completed result instead of re-calling the LLM.
The cache is **owner-scoped** (the lookup runs under `jobs_owner`), so a cache hit can never
cross users; `?bypass_cache=true` forces a fresh extraction.

---

## 6. Live status (Server-Sent Events)

- **Endpoint:** `GET /jobs/events` ([routes/jobs.py](../backend/app/api/routes/jobs.py)) returns
  `text/event-stream`. It polls `job_service.list_job_status()` every ~1.5s **inside**
  `with identity_scope(user_id)` (so RLS scopes the stream to the caller), emits
  `data: {job_id: {status, stage, progress}}` **only when something changes**, with `: ping`
  heartbeats. `progress` is a 0–100 percent and `stage` a human activity message ("Reading pages
  1–14"), both advanced by the extraction agent in real time (see §7), so the job page renders a
  live progress bar + step log.
- **Client:** a single shared `EventSource` behind a small external store
  ([lib/live-jobs.tsx](../frontend/lib/live-jobs.tsx)) mounted once by `LiveJobsProvider` in the
  `(app)` layout. Leaf components subscribe to just their job's slice via `useSyncExternalStore`,
  so one status change re-renders only that badge — never the whole list. REST supplies the full
  payload; SSE supplies liveness. Full detail in [frontend.md](frontend.md) §4.

---

## 7. Extraction pipeline

```mermaid
graph LR
    PDF[PDF on shared mount] -->|pypdf extract_text| DOC[Document/Page text]
    DOC -->|Jinja2 prompts| AG[Agent · OpenAI Agents SDK]
    AG -->|gpt-5.4-mini| OUT[BillingRecord / FlaggedRecord]
    OUT --> M[token usage · cost · duration]
```

- **PDF → text:** [PdfDocumentLoader](../backend/app/ai/loaders/pdf_loader.py) uses **`pypdf`**
  (`PdfReader.extract_text()`) behind a `DocumentLoader` strategy interface. A page that yields no
  text is treated as a scan: it is rendered with **PyMuPDF** and transcribed by the **vision model**
  ([vision_ocr.py](../backend/app/ai/loaders/vision_ocr.py)) — so scanned/image-only PDFs become
  text the agent reads normally, with no Tesseract/system OCR binary. OCR is bounded by
  `OCR_MAX_PAGES` and can be disabled with `OCR_ENABLED=false`.
- **Text → structured records:** the **OpenAI Agents SDK** (`openai-agents`) with **hand-written
  orchestration** in [orchestrator.py](../backend/app/ai/orchestrator.py) — no
  LangChain/LlamaIndex/CrewAI. Model **`gpt-5.4-mini`** (configurable via `OPENAI_MODEL`, kept in
  the `gpt-5.4` family, never `-pro`), reasoning effort `medium`, set in
  [config.py](../backend/app/ai/config.py).
- **Navigation tools:** the agent is handed a compact **page index** (page number, char count,
  preview) in its prompt and pulls full text on demand via two tools in
  [tools.py](../backend/app/ai/agents/extraction/tools.py): `read_page(n)` for a targeted re-read
  and **`read_pages([...])`** to batch a whole range (or the entire document) in one turn. The
  agent therefore controls exactly what enters its context window each turn, and never blindly
  loads an entire PDF.
- **Prompts:** Jinja2 templates under `app/ai/prompts/templates/extraction/` (`system.j2` /
  `user.j2`). The system prompt carries the domain rules plus an explicit **coverage** directive:
  account for every page and emit a record for every distinct provider episode, because silent
  under-extraction reads as missing data, not caution.
- **Scaling to large documents:** the agent loop is bounded by `EXTRACTION_MAX_TURNS`
  (default **30**, configurable; raised from a hardcoded 12). Combined with batched `read_pages`,
  this lets a single agent run cover 150–400-record documents across 190+ pages without the
  `MaxTurnsExceeded` failures and silent truncation that a one-page-per-turn reader hit. The
  trade-off is per-document cost/latency on the largest files (the whole document enters context);
  the natural next step for >200-page inputs is chunked orchestration with record de-duplication.
- **Output:** structured `BillingRecord` / `FlaggedRecord` (one record per provider episode;
  genuine ambiguity is flagged rather than guessed — see
  [extraction-agent skill](../.agents/skills/extraction-agent/SKILL.md) and [domain.md](domain.md)).
  Every `BillingRecord` carries a model-assigned **`confidence`** (0–1, per the system-prompt
  rubric); the UI colours rows `< 0.70` red ("flag for review") and the rest green.
- **Live progress:** the executor runs the agent via `Runner.run_streamed` and reports real
  progress from the agent's actual tool calls — a 0–100 percent + an activity message persisted to
  the job's `progress`/`stage` columns through `JobDAO.update_progress` (under the owner identity,
  so RLS still owns the writes) and streamed over SSE. Structured output isn't token-streamed, so
  progress is step/page-level, not per-record.

---

## 8. Frontend architecture (summary)

Next.js App Router with a public auth area and an authenticated `(app)` route group (no URL
segment) that shares one layout: the server-side auth gate, `AppHeader`, and `LiveJobsProvider`.
The browser calls FastAPI **directly** for REST and SSE (`credentials: include`); Next.js is the
renderer + auth gate + JWT-cookie minter, **not** a data proxy. A static `AppFooter` renders
site-wide. See [frontend.md](frontend.md) for routes, the live-update model, and UX scaffolding.

---

## 9. Data model (jobs)

Single `jobs` table is both record store and queue. Key columns (migrations
[0de1443cd0f2](../backend/alembic/versions/0de1443cd0f2_initial.py),
[b2f1a9c7d3e4](../backend/alembic/versions/b2f1a9c7d3e4_add_rls_and_ownership.py),
[c3a2b1d4e5f6](../backend/alembic/versions/c3a2b1d4e5f6_add_job_stage.py)):

| Column | Purpose |
| --- | --- |
| `id` | UUID PK (DB-generated) |
| `user_id` | owner — the RLS axis |
| `status` | `pending` / `processing` / `completed` / `failed` |
| `stage` | free-text live sub-step |
| `pdf_filename`, `pdf_path` | original name + path on the shared mount |
| `content_hash` | SHA-256 for result caching |
| `result` | extracted records / flagged rows |
| `retry_count`, `next_attempt_at` | retry budget + backoff schedule |
| `token_usage`, `cost_usd`, `processing_duration_seconds` | metrics |
| `started_at`, `completed_at`, `created_at`, `updated_at`, `error` | lifecycle/audit |

Indexes: `idx_jobs_user_id`, `idx_jobs_user_content (user_id, content_hash)`. See
[schema.md](schema.md) for the full definition.

---

## 10. Deployment & local-run topology

- **Docker Compose:** `web`, `api`, `worker` (×2 replicas), `postgres` — one `docker compose up`.
  Migrations run on start; the PDF mount is shared between api and worker.
- **Native local run** (Windows-friendly, no full Compose): `bash setup.sh` runs **only Postgres
  in Docker** on host port **5433** and writes gitignored `.env.local` overrides
  (DB connection strings + `PDF_MOUNT_PATH` → a real local dir, since the container path
  `/app/pdfs` doesn't exist on the host). Then three native servers:

  | Terminal | Command | Port |
  | --- | --- | --- |
  | API | `cd backend && bash run.sh api` | 8000 |
  | worker | `cd backend && bash run.sh worker` | — |
  | web | `cd frontend && pnpm dev` | 3000 |

  The browser (`:3000`) calls the API (`:8000`) directly; localhost ports are same-site so the
  `SameSite=Lax` cookies work cross-port.

---

## 11. Configuration & secrets

- **Backend:** `pydantic-settings` reads env at process start
  ([settings.py](../backend/app/config/settings.py)); nothing baked into the image.
- **Frontend:** runtime `process.env` on the server — **no** `NEXT_PUBLIC_*` for
  environment-varying values (those freeze into the client bundle).
- **Secrets** (`OPENAI_API_KEY`, `BETTER_AUTH_SECRET`, DB credentials, app DSN) are **server-side
  only** — never `NEXT_PUBLIC_`, never returned to the browser, never logged. The browser holds
  only `httpOnly` cookies. One built image runs unchanged across environments.

---

## 12. References

The non-obvious mechanisms above follow documented platform behaviour:

- **Row-Level Security & `FORCE`** — PostgreSQL 16 Manual, *Row Security Policies*:
  https://www.postgresql.org/docs/16/ddl-rowsecurity.html
- **Transaction-local settings** — `set_config(name, value, is_local)` / `current_setting()`,
  *System Administration Functions*: https://www.postgresql.org/docs/16/functions-admin.html
- **Atomic queue claiming** — `SELECT … FOR UPDATE … SKIP LOCKED`, *SELECT*:
  https://www.postgresql.org/docs/16/sql-select.html#SQL-FOR-UPDATE-SHARE
- **Pooling caveat (why transaction-scope matters)** — PgBouncer pooling modes:
  https://www.pgbouncer.org/features.html
- **Asymmetric token verification** — RFC 7519 (JWT), RFC 7517 (JWK Set), RFC 8037 (EdDSA/Ed25519
  for JOSE): https://datatracker.ietf.org/doc/html/rfc7519
- **Access-control failure modes** — OWASP Top 10 A01:2021 Broken Access Control:
  https://owasp.org/Top10/A01_2021-Broken_Access_Control/
- **Server-Sent Events** — WHATWG HTML Living Standard, *Server-sent events*:
  https://html.spec.whatwg.org/multipage/server-sent-events.html
- **Async DB I/O** — SQLAlchemy 2.0 asyncio + asyncpg:
  https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html
- **Schema migrations** — Alembic: https://alembic.sqlalchemy.org/en/latest/
- **PDF text extraction** — pypdf: https://pypdf.readthedocs.io/
- **Agent tool loop** — OpenAI Agents SDK (Python):
  https://openai.github.io/openai-agents-python/
