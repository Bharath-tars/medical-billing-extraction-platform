# Project Context & Delivery Summary

> What the system is, what was delivered, and the constraints that drove the design. Read
> alongside [ASSIGNMENT.md](../ASSIGNMENT.md) (binding spec), [architecture.md](architecture.md)
> (delivered design), [domain.md](domain.md) / [schema.md](schema.md) (extraction rules + output
> shape), [techstack.md](techstack.md) (choices), and the hand-written [design.md](design.md).

## 1. What this is

A full-stack, multi-user **medical-billing extraction platform**. An authenticated user uploads
billing PDFs; an async worker pool extracts structured billing records with an LLM agent; the
user sees only their own jobs and results. **Per-user isolation is enforced by PostgreSQL
Row-Level Security (RLS)** at the database layer — not by application `WHERE` clauses alone. The
two primary axes the build optimises for are **backend depth (auth + RLS + worker identity)** and
**AI agent / extraction design**.

The system is **delivered and runs end-to-end**: `docker compose up` (or the native `setup.sh`
path) brings up the frontend, auth, API, two workers, and Postgres; a user can sign up, upload,
and read isolated results with no further setup.

## 2. Architecture (delivered)

```mermaid
graph LR
    U[User] --> FE[Next.js + Better Auth :3000]
    FE -->|httpOnly JWT cookie| API[FastAPI :8000]
    API --> PG[(Postgres + RLS)]
    W[Worker x2] --> PG
    API -. shared pdfs/ volume .- W
    W --> OAI[OpenAI Agents SDK · gpt-5.4-mini]
```

- `postgres` (16-alpine) — healthchecked, starts first.
- `api` — runs `scripts/migrate.sh` (alembic `upgrade head`) then `python main.py` (uvicorn :8000).
- `worker` — `python worker.py`, **2 replicas**, waits for API health.
- `web` — Next.js + Better Auth on :3000.

PDFs live on a shared `pdfs/` volume mounted into both `api` and `worker` at `/app/pdfs`.

## 3. Milestones (all delivered)

| Milestone | Scope | Status |
|---|---|---|
| **M1** (core) | Better Auth sign-up/sign-in → protected pages read user-scoped data with RLS; the full auth → backend → RLS chain. | ☑ Done |
| **M2** (core) | Upload PDF → job owned by user → two workers claim safely → extraction runs → result persisted under the correct DB identity. | ☑ Done |
| **M3** (stretch) | Bounded retries w/ backoff, crash recovery for stalled `processing` jobs, content-based caching + bypass, live `/jobs/active`. | ☑ Done |
| **M4** (stretch) | Next.js dashboard: job list w/ status, completed extraction view, flagged records surfaced, live SSE updates. | ☑ Done |

The worker's identity was the key M2 sub-problem: it runs outside any HTTP request and has no
session, yet writes results under an RLS-correct identity (see [architecture.md](architecture.md) §3.5).

## 4. Delivered components

- **Auth + identity:** Better Auth (Next.js) issues an EdDSA JWT; FastAPI verifies it against the
  published JWKS and propagates the caller via a transaction-local `SET LOCAL app.user_id`.
- **RLS:** `billing_app` RLS-subject role (no owner, no `BYPASSRLS`); `ENABLE`+`FORCE` RLS on
  `jobs`; `jobs_owner` + `jobs_worker` policies — all in Alembic migrations.
- **Job lifecycle:** `JobDAO` (incl. `claim_next_job` with `FOR UPDATE SKIP LOCKED`,
  `recover_stalled`, `find_cached_by_fingerprint`), `JobService`, the full `/jobs` route set, SSE
  `/jobs/events`.
- **Extraction:** `pypdf` loader → hand-orchestrated OpenAI Agents SDK agent with `read_page` /
  batched `read_pages` tools and structured `BillingRecord`/`FlaggedRecord` output (each record with
  a model-assigned `confidence`); per-job `token_usage`/`cost_usd`/`processing_duration_seconds`.
  Runs via `Runner.run_streamed` to stream real 0–100 `progress` + activity messages.
  Scanned/image-only pages fall back to **vision-model OCR** (PyMuPDF render → transcribe), so a
  scanned PDF extracts instead of coming back empty.
- **Reliability:** `RetryPolicy` (retryable-vs-fatal + backoff), stalled-job recovery, per-user
  content-hash caching with bypass.
- **Frontend:** Next.js 15 App Router + Better Auth; enterprise shell (sidebar, indigo theme,
  light/dark toggle); analytics dashboard vs. operational jobs list; single-connection SSE live
  status with a **live progress bar + step log**, a per-row **confidence** column, and **CSV
  export**.
- **Tests:** unit (retry, services, metrics, token verifier) + integration (RLS isolation, full
  lifecycle incl. unhappy paths).

## 5. API contract (fixed — do not rename/remove)

| Method | Path | Notes |
|---|---|---|
| `POST` | `/jobs` | multipart PDF upload; job owned by caller. Optional cache-bypass flag. Same-user content match may return a cached completed job. |
| `GET` | `/jobs` | Caller's jobs; optional `?status=pending\|processing\|completed\|failed`. |
| `GET` | `/jobs/active` | Caller's currently-processing jobs as a list; never cached. |
| `GET` | `/jobs/{job_id}` | Full detail incl. result; another user's job is indistinguishable from not-found. |
| `DELETE` | `/jobs/{job_id}` | Cancel a pending job; `409` if already processing/completed. |
| `GET` | `/health` | Public; `{ "status": "ok", "db": "ok" }`, live DB check each call. |

**Required job metrics** on every job payload: `token_usage` (`input`/`output`/`total`),
`cost_usd`, `processing_duration_seconds` (JSON `null` until known).
**Lifecycle:** `pending → processing → completed | failed`; `pending → cancelled`. A job that
reaches `processing` never silently reverts (crash recovery handles stalls).

## 6. Hard constraints (honoured)

- **RLS, real.** App + worker connect as the **RLS-subject** `billing_app` role (never owner /
  `BYPASSRLS`). Identity propagates via `SET LOCAL` + `current_setting(...)` and stays correct
  under connection pooling (transaction-scoped). Isolation test: as user A, fetch user B's job by
  exact ID via API *and* directly as the app role — gets nothing.
- **Required stack:** Next.js, Better Auth (issued from the Next.js app), Python/FastAPI worker
  stack, Postgres + RLS.
- **No LLM orchestration frameworks** (LangChain/LlamaIndex/CrewAI/AutoGen). OpenAI Agents SDK for
  the tool loop; orchestration/state hand-written.
- **Model:** `gpt-5.4` family (`gpt-5.4-mini` here); **never** a `-pro` variant.
- **`docker compose up`** brings up the whole stack cleanly.
- **Git history** is incremental with honest messages; `.git/` intact.
- [design.md](design.md) is hand-written; a root `AGENTS.md` ships; a **Paxel** URL goes in design.md.

## 7. Extraction domain (essentials)

Full rules in [domain.md](domain.md); output shape in [schema.md](schema.md) /
[extraction.py](../backend/app/models/extraction.py).

- **One output row per provider episode**, not per itemized line; **prefer summary pages**.
- **Never merge insurer vs. third-party payments**; `ins_paid` is the combined insurer-side amount.
- **Pharmacy:** no CPT (`[]`); provider = pharmacy; PBMs are third parties; date = fill date.
- **Leave `null`, never guess** — no `"N/A"`/`"Unknown"`/`""`; `0.0` only when explicitly zero.
- **Flag genuine ambiguity** (`FlaggedRecord`, severity low/medium/high) over a confident-wrong row;
  don't over-flag.
- Ground-truth samples in [data/](../data) (`doc_0NN_gt.json`). **Field-naming note:** GT JSON uses
  camelCase (`treatmentDate`, `cptCodes`, `insPaid`) while the Pydantic models use snake_case —
  a mapping is needed when scoring (see [design.md](design.md) §7).

## 8. Field weights (scoring)

| Weight | Fields |
|---|---|
| High | `treatment_date`, `cpt_codes`, `total_charges`, `ins_paid`, `adjustment`, `payments`, `balance` |
| Medium | `provider`, `page`, `insurers`, `third_parties` |
| Low | `description` |

## 9. Evaluation axes (weight order)

1. **Backend depth (auth, RLS, worker identity) — primary.**
2. **AI: agent + tool design and extraction — primary.**
3. **Code quality** — clean API/service/DAO separation, explicit state, meaningful errors, tests.
4. **Full-stack runnability** — clone → `docker compose up` → sign up → upload → result.
5. **Frontend** — working-knowledge bar.
6. **Design document** — hand-written, precise, defensible.

The debrief is part of evaluation: the repo is walked live and any part must be explainable and
extensible at the code level.
