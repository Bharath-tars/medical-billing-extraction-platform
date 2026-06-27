# Project Context

> Working context for the Medical Billing Extraction Platform take-home. Captures what the
> system is, what ships in the starter, what is still stubbed, and the constraints that
> drive the design. Read alongside [ASSIGNMENT.md](../ASSIGNMENT.md),
> [domain.md](domain.md), [schema.md](schema.md), [design.md](design.md), and
> [techstack.md](techstack.md) (stack choices, architecture style, runtime-config & secrets).

## 1. What this is

A full-stack, multi-user **medical billing extraction platform**. An authenticated user
uploads medical billing PDFs; an async pipeline extracts structured billing records with an
LLM agent; the user sees only their own jobs and results. **Per-user isolation is enforced
by Postgres Row-Level Security (RLS)** at the database layer — not by application `WHERE`
clauses alone.

The repo ships as **scaffolding with `NotImplementedError` stubs**. The task is to implement
the job lifecycle, RLS + identity plumbing, the extraction pipeline, and the Next.js +
Better Auth frontend. The two primary grading axes are **backend depth (auth + RLS + worker
identity)** and **AI agent / extraction design**.

## 2. Architecture

```mermaid
graph LR
    U[User] --> FE[Next.js + Better Auth :3000]
    FE -->|OIDC access token cookie| API[FastAPI :8000]
    API --> PG[(Postgres + RLS)]
    W[Worker x2] --> PG
    API -. shared pdfs/ volume .- W
    W --> OAI[OpenAI Agents SDK]
```

Whole stack comes up with a single `docker compose up`:

- `postgres` (16-alpine) — healthchecked, starts first.
- `api` — runs `scripts/migrate.sh` (alembic `upgrade head`) then `python main.py` (uvicorn on :8000).
- `worker` — `python worker.py`, **2 replicas** by default, waits for API health.
- `web` (Next.js + Better Auth on :3000) — **not yet added**; the candidate wires it in.

PDFs live on a shared `pdfs/` volume mounted into both `api` and `worker` at `/app/pdfs`.

## 3. Milestones

| Milestone | Scope | Status |
|---|---|---|
| **M1** (core) | Better Auth sign-up/sign-in → protected page reads user-scoped data with RLS. Full auth → backend → RLS chain. | To build |
| **M2** (core) | Upload PDF → job owned by user → 2 workers claim safely → extraction runs → result persisted under the correct DB identity. | To build |
| **M3** (stretch) | Bounded retries w/ backoff, crash recovery for stalled `processing` jobs, content-based result caching + bypass flag, live `/jobs/active`. | To build |
| **M4** (stretch) | Next.js dashboard: job list w/ status, completed extraction view, flagged/uncertain records surfaced. | To build |

The worker's identity is the key M2 sub-problem: it runs outside any HTTP request and has no
session, yet must write results under an RLS-correct identity.

## 4. Current state: provided vs. stubbed

### Provided and working
- FastAPI wiring — [app/api/main.py](../backend/app/api/main.py), lifespan, exception handler, routers.
- Public `/health` endpoint with live DB check — [app/api/routes/health.py](../backend/app/api/routes/health.py).
- Async SQLAlchemy infra — [PostgresProvider](../backend/app/core/database/postgres.py), [ContextManager](../backend/app/core/context_manager.py), [BasePgDAO](../backend/app/dao/base_pg_dao.py).
- `Job` ORM model + initial Alembic migration (jobs table only) — [app/dao/models/job.py](../backend/app/dao/models/job.py), [versions/0de1443cd0f2_initial.py](../backend/alembic/versions/0de1443cd0f2_initial.py).
- Canonical Pydantic output types — [app/models/extraction.py](../backend/app/models/extraction.py).
- Complete **echo agent** example (executor, factory, prompts, orchestrator) demonstrating the OpenAI Agents SDK executor pattern — [app/ai/](../backend/app/ai/).
- Service container + DI — [app/service/container.py](../backend/app/service/container.py), [app/api/dependencies/container.py](../backend/app/api/dependencies/container.py).
- Structured logging, settings, snowflake/short-id helpers, time utils.

### Stubbed (the work to do)
- All `/jobs` routes — [app/api/routes/jobs.py](../backend/app/api/routes/jobs.py) (raise `NotImplementedError`).
- [JobService](../backend/app/service/job_service.py) — create / get / list / active / cancel.
- [ExtractionService](../backend/app/service/extraction_service.py) — `process_job` (load PDF, run orchestrator, persist result/error).
- [JobDAO](../backend/app/dao/pg/job_dao.py) — all methods, incl. concurrency-safe `claim_next_job` and `recover_stalled`.
- Worker loop body — [app/worker/loop.py](../backend/app/worker/loop.py) (claim/process currently commented out).
- Real extraction pipeline — orchestrator only runs echo and returns empty `billing_records` — [app/ai/orchestrator.py](../backend/app/ai/orchestrator.py).
- **RLS policies + the RLS-enforced application DB role** — none exist yet.
- **Entire `frontend/`** (Next.js + Better Auth) — placeholder README only.

## 5. API contract (fixed — do not rename/remove)

| Method | Path | Notes |
|---|---|---|
| `POST` | `/jobs` | multipart PDF upload; job owned by caller. Optional cache-bypass flag. Same-user content match may return a cached completed job. |
| `GET` | `/jobs` | Caller's jobs; optional `?status=pending\|processing\|completed\|failed`. |
| `GET` | `/jobs/active` | Caller's currently-processing jobs as a list; never cached. |
| `GET` | `/jobs/{job_id}` | Full detail incl. result; another user's job must be indistinguishable from not-found. |
| `DELETE` | `/jobs/{job_id}` | Cancel a pending job; `409` if already processing/completed. |
| `GET` | `/health` | Public; `{ "status": "ok", "db": "ok" }`, live DB check each call. |

**Required job metrics (M2+)** on every job payload: `token_usage` (`input`/`output`/`total`),
`cost_usd`, `processing_duration_seconds`. Use JSON `null` until known.

**Job lifecycle:** `pending → processing → completed | failed`; `pending → cancelled`. A job
that reaches `processing` must never silently revert to `pending` (crash recovery handles
stalls).

## 6. Hard constraints

- **RLS, real.** App + worker connect as an **RLS-subject role** (`APP_DB_CONNECTION_STRING` →
  `billing_app`), never the owner / `BYPASSRLS` role (`POSTGRES_CONNECTION_STRING` →
  `billing`, migrations only). User identity must propagate into the DB session (e.g.
  `SET LOCAL` + `current_setting(...)`), and stay correct under connection pooling. The
  isolation test: as user A, fetch user B's job by exact ID via API *and* directly as the app
  role — must get nothing.
- **Required stack:** Next.js (frontend), Better Auth (auth, issued from the Next.js app),
  the provided Python/FastAPI worker stack, Postgres + RLS.
- **No LLM orchestration frameworks** (LangChain, LlamaIndex, CrewAI, AutoGen). OpenAI Agents
  SDK for the tool-calling loop is encouraged; orchestration/state/handoffs must be
  hand-written.
- **Model selection:** use the **`gpt-5.4` family** — `gpt-5.4`, `gpt-5.4-mini`, or
  `gpt-5.4-nano` — matched to the job. **Never use `gpt-5.4-pro` or any `-pro` variant.**
- **API budget:** keep LLM calls modest; do as much offline (parsing, fixtures, deterministic
  logic) as possible before spending tokens. The starter ships a working `OPENAI_API_KEY`.
- **`docker compose up` must bring up the whole stack** cleanly; broken startup zeroes the
  affected milestones.
- **Git history matters** — incremental, honest, small coherent commits; no squash-to-one,
  no re-init; submit with `.git/` intact.
- [design.md](design.md) is **hand-written** (walked through live at debrief, not
  AI-generated); a root `AGENTS.md` is required; a **Paxel** report URL goes in design.md.

## 6.1 Evaluation axes (in weight order)

1. **Backend depth (auth, backend, RLS) — primary.** Is isolation truly DB-enforced? Is the
   identity topology coherent and defensible? Does the worker handle identity correctly?
2. **AI: agent + tool design and extraction — primary.** Tool choices and why; how the agent
   navigates an unseen document, handles tables split across pages, signals uncertainty;
   field-level accuracy + flagging quality on a held-out set.
3. **Code quality** — clean API/service/DAO separation, explicit state (no global mutable
   objects), meaningful errors, tests for core logic + at least one end-to-end lifecycle test
   with an unhappy path, useful root `AGENTS.md`.
4. **Full-stack runnability** — clone → `docker compose up` → sign up → upload → see result,
   no guesswork.
5. **Frontend** — working knowledge bar.
6. **Design document** — hand-written, precise, defensible.

The debrief call is part of evaluation: you walk the repo live and must explain/extend any
part. Anything you cannot defend at the code level should not be in the submission.

## 7. Extraction domain (essentials)

Full rules in [domain.md](domain.md); output shape in [schema.md](schema.md) /
[extraction.py](../backend/app/models/extraction.py).

- **One output row per provider episode**, not per itemized line.
- **Prefer summary pages** over re-summing itemized rows.
- **Never merge insurer vs. third-party payments**; `ins_paid` is the combined insurer-side amount.
- **Pharmacy records:** no CPT codes (`[]`); provider = pharmacy; PBMs are third parties; date = fill date.
- **Leave blank/`null`, never guess** — no `"N/A"`/`"Unknown"`/`""`. `0.0` only when explicitly zero.
- **Flag genuine ambiguity** (`FlaggedRecord`, severity low/medium/high) instead of emitting a
  confident-but-wrong row; but don't flag everything.
- Ground-truth samples live in [data/](../data) (`doc_0NN_gt.json`). **Note the field-naming
  mismatch:** GT JSON uses camelCase (`treatmentDate`, `cptCodes`, `insPaid`) while the
  Pydantic models use snake_case (`treatment_date`, `cpt_codes`, `ins_paid`) — needs a
  mapping when scoring against ground truth.

## 8. Field weights (scoring)

| Weight | Fields |
|---|---|
| High | `treatment_date`, `cpt_codes`, `total_charges`, `ins_paid`, `adjustment`, `payments`, `balance` |
| Medium | `provider`, `page`, `insurers`, `third_parties` |
| Low | `description` |

## 9. Backend layout (host-side; `/app` in container)

```
backend/app/
  api/        FastAPI app, routes (health, jobs), DI container
  config/     pydantic-settings (settings.py)
  core/       DB provider, context manager, logging, id/time helpers
  dao/        BasePgDAO, models (Job + TimestampBase), pg/job_dao.py
  models/     extraction.py — canonical BillingRecord / FlaggedRecord
  service/    base_service, container, job_service, extraction_service, exceptions
  ai/         orchestrator, context (RunContext), types (Document/RunMetrics),
              tools, agents/ (echo executor + factory), prompts/ (Jinja templates)
  worker/     loop.py — poll → recover_stalled → claim_next_job → process_job
main.py       uvicorn entry   worker.py  background loop entry
alembic/      migrations      scripts/migrate.sh  migrate then exec process
```

## 10. Open design decisions to settle

- **Auth topology (decided — see [techstack.md](techstack.md) §3):** Better Auth issues OIDC
  tokens from the Next.js app (1h access / 7d refresh, `httpOnly` cookies, tenant-aware); the
  FastAPI API verifies the access token to learn the caller. Still to settle in code: where
  Better Auth tables live and exactly how the API validates the token.
- **Identity → DB:** mechanism to set the per-request user (`SET LOCAL app.user_id = ...`)
  and how it behaves under the SQLAlchemy pool (transaction-scoped reset).
- **Worker identity:** how a session-less worker assumes the job owner's identity before writing.
- **Schema growth:** add `users` (Better Auth) and `user_id` ownership + content fingerprint
  (for caching) to `jobs`; add RLS policies + `billing_app` role via migration.
- **Caching:** content fingerprint (e.g. SHA-256 of PDF bytes) scoped per-user; bypass flag.
- **Metrics bridge:** map raw Agents SDK `Usage` → `RunMetrics` → persisted job metrics + `cost_usd` from documented pricing.

## 11. Deliverables checklist

- [ ] Full-stack impl: Next.js + Better Auth frontend, Python API + worker, Postgres w/ RLS — M1 + M2, plus as much M3/M4 as time allows.
- [ ] Tests: core extraction logic + ≥1 end-to-end lifecycle test with an unhappy path.
- [ ] Hand-written [docs/design.md](design.md) incl. topology, RLS sections, honest accuracy/failure analysis, and Paxel URL.
- [ ] Root `AGENTS.md` (project layout, how to run/test, conventions, the AI-native workflow used).
- [ ] Alembic migrations for all added schema, **including RLS policies and the app role**.
- [ ] `docker-compose.yml`, `Dockerfile`(s), `.env.example` that run cleanly together (incl. the `web` service).
- [ ] `README.md` taking a reviewer from clone → `docker compose up` → signed-in + uploading.
- [ ] `.git/` history with incremental commits.

## 12. Working approach (recommended order)

1. **Read first:** [README.md](../README.md), [ASSIGNMENT.md](../ASSIGNMENT.md), all of `docs/`; work sample PDFs against ground truth in [data/](../data) before writing extraction code.
2. **M1 spine:** add `users`/auth tables + Better Auth; create the RLS-enforced `billing_app` role and RLS policies via migration; wire identity propagation (`SET LOCAL` + `current_setting`); prove the isolation test passes.
3. **M2 pipeline:** implement `JobDAO` (incl. atomic `claim_next_job`), `JobService`, `/jobs` routes, worker loop, `ExtractionService.process_job`, and the real extraction agent; persist metrics.
4. **M3 hardening:** retries+backoff, stalled-job recovery, content-fingerprint caching + bypass, live `/jobs/active`.
5. **M4 frontend:** dashboard listing jobs, completed extraction view, flagged records surfaced.
6. Commit incrementally throughout; keep `docker compose up` green at each slice.
