# Design Document

**Candidate:** Bharath
**Date submitted:** 2026-06-27
**Time spent:** ~5 focused days (M1/M2 spine first, then M3 reliability, frontend, and an
accuracy pass on the extraction agent)

---

## 1. System Overview

The platform is four cooperating processes over **one** Row-Level-Security-enabled PostgreSQL,
which is both the system of record and the job queue:

- **web** — Next.js 15 (App Router) with Better Auth for sign-up/sign-in and session management.
- **api** — FastAPI (async) exposing the `/jobs` REST contract plus an SSE status stream.
- **worker** ×2 — an async polling loop that claims jobs, runs the extraction agent, and writes
  results.
- **postgres** — Postgres 16 with RLS policies that make per-user isolation a database guarantee.

A signed-in user uploads a billing PDF; the API verifies the user's identity, writes a `pending`
job owned by that user, and stores the PDF on a shared volume. A worker atomically claims the
job, extracts structured `BillingRecord`/`FlaggedRecord` rows with an OpenAI Agents SDK agent,
and persists the result and metrics under the **job owner's** database identity. The browser
sees the job advance live over Server-Sent Events and reads the result — and every read and
write, on every path, is filtered by RLS to the owning user.

```
Browser ──auth/JWT-cookie──> Next.js (web) ──JWKS──> FastAPI (api) ──SET LOCAL app.user_id──> Postgres+RLS
                                                          │                                        ▲
                                                          └────────── shared pdfs/ volume ─────────┤
                                                                       worker ×2 ──claim/process───┘──> OpenAI gpt-5.4-mini
```

---

## 2. Authentication, Identity & Isolation (primary section)

### 2.1 Topology

**Better Auth, running inside the Next.js app, owns session creation and validation.** It stores
sessions in Postgres and hashes passwords with a native `crypto.scrypt` (`frontend/lib/auth.ts`).
The FastAPI API deliberately does **not** share a session table or a signing secret. Instead,
Better Auth's `jwt` plugin issues a short-lived **EdDSA JWT** whose `sub` is the user id, and
publishes the public keys at `/api/auth/jwks`.

After sign-in (and on any `401`), the browser calls the Next.js route
`frontend/app/api/jwt-cookie/route.ts`, which mints that JWT and stores it in an **`httpOnly`**
`billing.jwt` cookie (1-hour lifetime). The browser presents that cookie to the API, which
verifies it against the JWKS with PyJWT + `PyJWKClient`
(`backend/app/api/dependencies/token.py`) and extracts the `user_id`
(`backend/app/api/dependencies/auth.py`).

**Why JWT-over-JWKS instead of a shared session table or shared secret:** the API stays
**stateless** and holds **no signing secret** (asymmetric verification only), so a leak of the
API's config cannot forge a session; the auth service and the API can scale and deploy
independently; and the trust boundary is a single, inspectable artifact (the token + the public
key set). The cost — a JWKS fetch on a cold cache and ≤1h token staleness — is acceptable for
this workload.

**Trust boundary:** the browser holds only `httpOnly` cookies; every privileged action (token
verification, DB access, OpenAI calls) happens server-side. The API and worker connect as a
least-privilege role that cannot bypass RLS.

### 2.2 RLS Enforcement

The owned table is `jobs`. Migration
`backend/alembic/versions/b2f1a9c7d3e4_add_rls_and_ownership.py` does the following:

- Creates the application role **`billing_app`** with `LOGIN` and **only** `CONNECT` + `USAGE` +
  DML on `jobs` (and sequence usage). It is **not** the table owner, has **no `BYPASSRLS`**, and
  is **not** a superuser — so RLS always applies to it.
- `ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;` **and `FORCE ROW LEVEL SECURITY;`** so the policy
  applies even to the table owner.
- Two policies:
  - **`jobs_owner`** — `USING (user_id = current_setting('app.user_id', true))` with the **same
    `WITH CHECK`**. A row is readable and writable only by its owner. When `app.user_id` is unset
    the setting is `NULL`, the predicate is false, and the result is **default-deny**.
  - **`jobs_worker`** — `USING (current_setting('app.is_worker', true) = 'on')` with
    `WITH CHECK (true)`. This lets the inherently cross-user queue operations (claim/recover) see
    pending rows, but only inside statements that explicitly set `app.is_worker`.

The migration/owner role (`POSTGRES_CONNECTION_STRING`) is used by Alembic only; the app and
worker use `APP_DB_CONNECTION_STRING` → `billing_app`.

### 2.3 Connection Pooling Interaction

Identity reaches the database through `backend/app/core/context_manager.py`, which, **inside each
transaction**, runs:

```sql
SELECT set_config('app.user_id', :uid, true);   -- third arg is_local = true
```

The `true` makes the setting **transaction-local**: Postgres resets it at `COMMIT`/`ROLLBACK`.
SQLAlchemy's async engine pools physical connections, but because the GUC is bound to the
transaction (not the session/connection), it **cannot survive onto a pooled connection reused by
a different request**. A *session*-scoped `SET` (or `set_config(..., false)`) would leak across
the pool — this design avoids that class of bug by construction. Every `jobs` access runs inside
such a transaction via `ContextManager.session()`, so the policy always has the right `user_id`.

### 2.4 The Worker's Identity

The worker has no HTTP request and no session (`backend/app/worker/loop.py`). It uses two
identity scopes:

- `recover_stalled()` and `claim_next_job()` run under `identity_scope(is_worker=True)` → they
  set `app.is_worker='on'` and are admitted by `jobs_worker` to operate across owners (the queue
  is a system concern).
- `process_job(job_id)` runs under `identity_scope(job["user_id"])` → it sets `app.user_id` to
  the **claimed job's owner**, so every result read/write is governed by `jobs_owner` for that
  user.

The worker never sets `is_worker` while writing a result, so it can never write under, or read,
the wrong user's rows. The cross-user capability is scoped to exactly the two queue statements
that need it.

### 2.5 The Isolation Guarantee

A request from user A can never read user B's rows even if an application `WHERE` clause is wrong
or missing, because every `jobs` access is filtered by the `jobs_owner` policy against the
transaction-local `app.user_id`, enforced by Postgres beneath the application — and the app role
cannot bypass it. This is proven by `backend/tests/integration/test_rls_isolation.py`, which
runs as the `billing_app` role and asserts: user B's `get`/`list` cannot see user A's job; an
unset identity is default-denied entirely; `WITH CHECK` blocks creating a row owned by another
user; and the worker policy alone permits a cross-user claim. At the HTTP layer the API returns
`404` for a job the caller does not own — because the service maps an invisible row to
`JobNotFoundException` — so another user's job is indistinguishable from one that does not exist.

---

## 3. Agent Design

### 3.1 Tools

Defined in `backend/app/ai/agents/extraction/tools.py`:

- **`read_page(page_num: int) -> str`** — returns one page's full text. For a targeted re-read.
- **`read_pages(page_nums: list[int]) -> str`** — returns several pages at once, each under a
  `=== Page N ===` header. This is the workhorse: the agent batches a range (or the whole
  document) in a single turn.

The agent is also handed, in its prompt, a compact **page index** (page number, char count, and
a 240-char preview per page — built in `executor.py::_page_index`). Tools considered and
rejected: a single "dump the whole document" input (blows the context window and cost on large
PDFs, and removes the agent's ability to be selective) and per-table extractors (too brittle for
the format variety). The page-index-plus-on-demand-read design keeps the context window **small
and explainable on every turn** while still letting the agent reach any page.

### 3.2 Navigation Strategy

The agent first sees the page index, which tells it the document's size and a preview of each
page, then pulls the pages it needs with `read_pages`. The system prompt instructs it to read in
batches (not one page per turn) and to **cover the entire document**. Tables that split across
pages are read as a contiguous range and emitted as one record whose `page` is a range
(e.g. `"12-14"`). It prefers a summary page over re-summing itemized rows when one exists.

### 3.3 State Management

State lives in a single `RunContext` (`backend/app/ai/context.py`) — the parsed `Document`
(pages), the Jinja prompt loader, and a session id — shared across every tool call for one
document run. The agent's structured output is `ExtractionAgentOutput`
(`agents/extraction/schema.py`). Orchestration is hand-written
(`backend/app/ai/orchestrator.py`): there is no framework holding hidden state; what persists
across turns is exactly the `RunContext` plus the SDK's message history, and the orchestrator
owns the metrics aggregation. This is why the context window on each turn is fully describable:
system prompt + tools + the page index in the user prompt + prior tool results.

### 3.4 Uncertainty and Flagging

Rules live in `system.j2`. The agent emits a `FlaggedRecord` (severity + affected `fields` +
`page`, with `row` when it maps to a record) when 4+ of the 5 money fields are unresolvable, when
a payment exists but the payer is genuinely undeterminable, when total charges cannot be found,
or when column-to-value mapping is ambiguous. It is explicitly told **not to over-flag** — most
rows should land in `records` with defensible values. The product reason: in legal billing a
confidently-wrong number is the worst outcome, so an honest flag beats a guess, but a system that
flags everything has abdicated the extraction.

On top of the binary flag, every `BillingRecord` carries a model-assigned **`confidence`** (0–1)
scored against a rubric in `system.j2` (clear/unambiguous → high; inferred money fields or payer →
lower). The UI surfaces it per row and treats `< 0.70` as "flag for review" (red), the rest green —
so the attorney sees, at a glance, exactly which rows to double-check. Confidence and flagging are
complementary: flagging marks structural ambiguity; confidence quantifies per-row trust.

---

## 4. Job Queue & Reliability

### 4.1 Worker and Concurrency

The `jobs` table is the queue. Two workers never claim the same job because claiming is a single
statement (`backend/app/dao/pg/job_dao.py`):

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

`FOR UPDATE` row-locks the candidate; `SKIP LOCKED` makes a second worker skip a row the first
already locked and take the next one instead. Remove `SKIP LOCKED` and the second worker blocks
on, then re-reads, the same row — double-processing or serialization. The claim flips the row to
`processing` and stamps `started_at` atomically, so a claimed job is immediately invisible to
other claimers.

### 4.2 Crash Recovery

`recover_stalled()` resets jobs stuck in `processing` whose `started_at` is older than
`STALLED_JOB_TIMEOUT_MINUTES` back to `pending`, so a crashed worker's job is re-claimed. A
`processing` job never silently reverts — only this recovery sweep moves it, which keeps the
"never silently go back to pending" invariant explicit and auditable.

### 4.3 Status Transitions

`pending → processing` (claim) → `completed` | `failed` (in
`backend/app/service/extraction_service.py`); `pending → cancelled` (DELETE);
`processing → pending` only via `recover_stalled` or a retryable failure (with `next_attempt_at`
set to a backoff time). `status` is the coarse lifecycle; **`stage`** is a free-text sub-step
(`loading_pdf → extracting → completed`) written for the live UI.

### 4.4 Retry Policy

`backend/app/service/retry_policy.py` classifies failures by exception type/name and HTTP-ish
status: timeouts, connection errors, and `408/409/425/429/5xx` are **retryable** (up to
`MAX_RETRIES`, default 3, with exponential backoff `base * 2^(attempt-1)` capped); everything
else (e.g. a `ValueError` from a corrupt PDF) is **fatal** and goes straight to `failed`. There
is no hard dependency on the OpenAI SDK's error classes. Tested in
`tests/unit/test_retry_policy.py` and `tests/unit/test_extraction_service.py` (transient →
requeue with backoff; fatal → failed).

### 4.5 Cost and Latency Tracking

Per job the worker persists `token_usage` (JSONB: input/output/total/reasoning/cached_input),
`cost_usd`, and `processing_duration_seconds`. Token counts come from the Agents SDK run;
`cost_usd` is computed in `backend/app/ai/metrics.py` from a per-model price table for the
`gpt-5.4` family (cache-aware); duration is wall-clock from worker start to terminal state.
The pricing assumption is documented in `metrics.py` and is the one thing to revisit if rates
change.

### 4.6 Result Caching

On upload the API fingerprints the file with `content_hash` = SHA-256 of the bytes
(`backend/app/api/routes/jobs.py`). `find_cached_by_fingerprint` looks up a prior **completed**
job with the same hash — and because that lookup runs under the owner's RLS identity, a cache hit
is **inherently per-user** and can never cross the isolation boundary. A hit returns a new job
record already in `completed` status reusing the prior result and metrics; `?bypass_cache=true`
forces a fresh extraction. Failure modes: a hash collision (cryptographically negligible),
identical content under a different filename (correctly a hit — filename is irrelevant), and
genuinely different bytes (a miss). The index `idx_jobs_user_content (user_id, content_hash)`
keeps the lookup cheap.

---

## 5. Frontend

The UI lets a user sign up/in, upload a PDF (with a bypass-cache toggle), and watch their jobs
and results live. It is Next.js 15 App Router with a public auth area and an authenticated
`(app)` route group sharing one layout (server-side auth gate + header + live provider). It talks
to FastAPI **directly** for REST and SSE (`credentials: include`); Next.js is the renderer, auth
gate, and JWT-cookie minter, not a data proxy. Live status uses a **single** `EventSource` behind
an external store (`useSyncExternalStore`) so a status change re-renders only the affected row,
not the table. The shell is an enterprise layout (left sidebar, indigo theme, light/dark toggle);
the **Dashboard** is an analytics view (KPI tiles + charts) distinct from the **Jobs** operational
list. While a job runs the detail page shows a **live progress bar + step log** driven by the
`progress`/`stage` SSE slice; the records table shows the **confidence** column (red `< 70%`), and a
completed job exports to **CSV** client-side. UI is shadcn/ui + Tailwind. AI coding assistance was used for component scaffolding
and styling (see the Paxel report in §8); the working-knowledge bar, not design mastery, was the
target. Detail in `docs/frontend.md`.

---

## 6. Code Structure & Tooling

The backend is strictly layered: **API route → Service → DAO → `ContextManager.session()` →
Postgres**. Routes do HTTP shaping only; all SQL lives in `dao/pg/job_dao.py`; business rules
live in `service/`. Boundaries speak dicts, not ORM instances. There is no global mutable state —
dependencies are injected via a `ServiceContainer` shared by the API (`app.state`) and the
worker. The frontend separates server concerns (auth gate, JWT minting) from client concerns
(REST client, live store). The root `AGENTS.md` captures the layout, how to run/test, and the
conventions that keep these boundaries intact (RLS identity rules, no `NEXT_PUBLIC_*` secrets,
OpenAI Agents SDK only). **With more time** I would add a chunked/streamed orchestration path for
very large documents (see §7) and broaden CPT handling on imaging-style bills.

---

## 7. Accuracy and Failure Analysis

Measured with a field-level harness over all 12 `data/` sample docs vs their `_gt.json` ground
truth (records aligned by date + amount + provider; money compared numerically; sets for
cpt/insurers).

**Baseline (initial agent, one-page-per-turn reader, `max_turns=12`):**
- **Record precision 98.8%** (243/246) — the agent rarely invents a record.
- **Record recall 53.2%** (243/457) — it missed nearly half, concentrated entirely in large
  documents.
- Strong fields: `total_charges`/`ins_paid` ~92%, `adjustment` ~91%, `balance` ~87%, `provider`
  100%, `insurers` 100%, `third_parties` 99%.
- **Two hard failures**: the 153-page and 136-page docs raised `MaxTurnsExceeded` (0 records).
  Under-extraction on the 44-page (66%), 42-page (58%), and 194-page (5% of 150 records) docs.

**Honest scoring caveats (these understate raw accuracy):**
- `treatment_date` scored low until normalized — the model preserves the on-bill format
  (`02/01/2023-12/07/2024`) while GT uses spaced/`-`/`|` variants; after normalizing whitespace
  and separators the dates are largely correct.
- `page` scores ~0% because the model cites the real source page while GT uses `1` uniformly — a
  convention mismatch, not an error.
- `cpt_codes` is **genuinely weaker** on imaging/radiology-style bills (two docs returned `[]`
  where GT lists many codes) — a real gap, not a scoring artifact.

**Root cause:** reading one page per turn against a 12-turn cap meant long documents could not be
fully read.

**Fix (committed):** a batched `read_pages` tool, `EXTRACTION_MAX_TURNS=30` (configurable), and an
explicit full-document **coverage** directive in the prompt. Before → after record recall:

| Doc | Pages / GT records | Before | After |
|---|---|---|---|
| doc_005 | 44 / 80 | 66% | **100%** |
| doc_007 | 153 / 400 | `MaxTurnsExceeded` | **99%** (397/400) |
| doc_008 | 42 / 100 | 58% | **86%** |
| doc_011 | 194 / 150 | 5% | **99%** (149/150) |
| doc_012 | 136 / 120 | `MaxTurnsExceeded` | **100%** (120/120) |

Overall recall across the set moved from ~53% to ~98%, with precision holding near 99%. The
trade-off is cost/latency on the largest files (the whole document now enters context, e.g. the
153-page doc ≈ $0.28 and ~4 min). **Next steps:** per-document-type CPT handling for radiology
rows; chunked/streamed orchestration with record de-duplication for >200-page inputs to bound
context and cost; and date/page normalization in the eval itself.

---

## 8. AI Usage

AI coding assistance was used throughout the build, as the assignment expects. The full,
derived profile of how it was used is in the Paxel report:

**Paxel report URL:** https://paxel.ycombinator.com/

> *(Run Paxel locally over this project's sessions and replace the URL above with the generated
> project-specific report link before submitting.)*

---

## 9. Extending the Design (debrief prep)

- **Per-user → per-tenant isolation.** Add a `tenant_id` to `jobs` (and to the identity claim in
  the JWT). The RLS policy becomes `tenant_id = current_setting('app.tenant_id', true)` instead
  of (or in addition to) `user_id`; the identity plumbing sets `app.tenant_id` from the verified
  token. Schema change + policy change + one extra `SET LOCAL` — no application-filter rewrite,
  because the boundary is already in the database.
- **Cross-tenant document sharing.** Introduce an additive `job_shares(job_id, tenant_id)` table
  and an **additional** permissive policy `USING (EXISTS (SELECT 1 FROM job_shares s WHERE
  s.job_id = jobs.id AND s.tenant_id = current_setting('app.tenant_id', true)))`. Because RLS
  permissive policies are OR-ed, this grants read to explicitly-shared rows **without** weakening
  the default-deny base policy.
- **Multi-worker / multi-region.** The single Postgres queue generalizes to a
  partitioned/sharded queue or a durable workflow engine; identity travels to a detached worker
  exactly as it does today — as the job's `user_id`/`tenant_id`, re-applied via `SET LOCAL`
  before any write — so a worker in another region establishes the correct DB identity from the
  job row alone, with no ambient session to leak.

---

## 10. Open Questions

- **Scanned documents.** Handled: pages with no `pypdf` text are rendered (PyMuPDF) and
  transcribed by the vision model before extraction (`OCR_ENABLED`, capped by `OCR_MAX_PAGES`).
  Open: the accuracy bar on scanned bills, and whether OCR's extra vision calls should count
  toward the job's `cost_usd`/`token_usage` (today they don't).
- **Very large documents.** What is the expected upper bound on pages/records? That decides
  whether single-agent batching suffices or chunked orchestration is required.
- **Ground-truth conventions.** Confirming the intended `page` and date-format conventions would
  let the eval score the agent fairly on those fields.
- **Retention & audit.** Are there retention, audit-log, or right-to-deletion requirements that
  would add tables (and their own RLS policies) to the model?
