# Medical Billing Extraction Platform

An authenticated, multi-user platform where attorneys and paralegals upload medical-billing
PDFs and receive structured, source-cited financial summaries — with every user seeing **only
their own** jobs and results, enforced at the database layer by PostgreSQL Row-Level Security
(RLS).

> **Business context.** In litigation and insurance-dispute work, structured billing data is a
> prerequisite for every downstream analysis (damages models, lien negotiation, demand
> packages). The documents are messy — scanned ledgers, CMS-1500 forms, multi-provider
> bundles, pharmacy printouts — and a silent error (a wrong amount, a missed adjustment, the
> wrong provider) has real financial and legal consequences. Two properties therefore drive
> every design decision here: **data isolation that holds even when application code is buggy**,
> and **extraction that is honest about uncertainty** rather than confidently wrong.

---

## What it does

- **Sign in and upload.** Email/password auth (Better Auth) on a Next.js 15 frontend; a signed-in
  user uploads a billing PDF and a job is created, owned by that user.
- **Extract asynchronously.** A background worker pool claims the job, runs an OpenAI Agents SDK
  extraction agent over the document, and persists structured `BillingRecord` / `FlaggedRecord`
  rows plus run metrics (token usage, USD cost, wall-clock duration).
- **Watch it work, live.** While the worker runs, the job page streams **real, step-by-step
  progress** over Server-Sent Events — a 0–100 bar plus a log of what the agent is doing
  ("Reading pages 1–14", "Extracting structured records", "Extracted N records").
- **Read, score, and export.** Each extracted row carries a **confidence score**; rows below 70%
  are tinted red and marked "flag for review", the rest green. One click **exports the records to
  CSV** (opens in Excel). Everything is scoped strictly to the owner.
- **Handles scans.** Image-only / scanned PDFs are detected and read with **vision-model OCR**
  (no Tesseract or system OCR binary), so a scanned bundle extracts instead of failing.
- **Stay isolated.** A request from user A can never read user B's data, even if an application
  `WHERE` clause is wrong or missing, because isolation is enforced by RLS policies in Postgres,
  not by trusting application code.

## Design highlights

| Concern | Approach | Why it matters (outcome) |
|---|---|---|
| **Per-user isolation** | RLS `FORCE`d on `jobs`; app connects as a non-owner, non-`BYPASSRLS` role; identity set per-transaction via `SET LOCAL app.user_id` | Isolation survives application bugs and connection pooling — the security boundary is in the database, not the code path. |
| **Worker identity** | Queue ops run under an `is_worker` flag; result writes run under the job owner's identity | A detached background process never becomes a hole that bypasses isolation. |
| **Concurrency** | Single-statement claim with `FOR UPDATE SKIP LOCKED` over the `jobs` table | Two workers never double-process a job; no external broker (Redis/Celery) to operate. |
| **Reliability** | Bounded retries with exponential backoff, stalled-job recovery, content-hash result caching | Transient LLM/API failures self-heal; identical re-uploads return instantly without re-spend. |
| **Agent design** | Hand-written orchestration; a page-index prompt + on-demand `read_page` / batched `read_pages` tools; structured output | The model's context window is controlled and explainable on every turn; scales from 1-page to 190+-page documents. |
| **Uncertainty** | Explicit `flagged` rows (severity + affected fields) instead of guessing | A flagged row scores better than a confident-wrong one — the failure mode that matters in legal work. |
| **Confidence** | A model-produced `confidence` (0–1) per record; `< 70%` → red "flag for review", else green | The attorney sees, per row, how much to trust the extraction. |
| **Transparency** | Live `progress` (0–100) + activity messages streamed from the agent's real tool calls | The user watches the pipeline (loading → reading pages → extracting → saving) in real time. |

---

## Architecture

```mermaid
graph LR
    B[Browser] -->|same-origin: auth, /api/jwt-cookie| W[Next.js web :3000]
    B -->|cross-origin REST + SSE, httpOnly JWT cookie| A[FastAPI api :8000]
    W -->|JWKS at /api/auth/jwks| A
    A -->|app role + SET LOCAL app.user_id| P[(Postgres 16 + RLS)]
    K[worker x2] -->|claim/recover is_worker, process as owner| P
    K -->|OpenAI Agents SDK| O[gpt-5.4-mini]
    W -. Better Auth session/user tables .-> P
```

Four cooperating processes share **one** RLS-enabled Postgres, which is both the system of record
and the job queue. Full detail in [docs/architecture.md](docs/architecture.md); the rationale for
each technology choice is in [docs/techstack.md](docs/techstack.md).

---

## Quickstart

### Prerequisites
- Docker with Compose v2 (the one-command path), **or** Docker + Node 20+/pnpm + [uv](https://docs.astral.sh/uv/) for the native local path.
- A repo-root `.env` (copy from [`.env.example`](.env.example)). Set `OPENAI_API_KEY` and a real
  `BETTER_AUTH_SECRET`. Every variable and which side consumes it is documented in `.env.example`.

### Option A — Docker Compose (whole stack, one command)
```bash
cp .env.example .env          # then set OPENAI_API_KEY + BETTER_AUTH_SECRET
docker compose up --build
```
Brings up `postgres`, `api`, two `worker` replicas, and `web`. The API container runs migrations
before serving. Open **http://localhost:3000**, sign up, and upload a PDF.

### Option B — Native local run (Windows-friendly)
Runs only Postgres in Docker (host port `5433`) and the app processes natively. One-time setup:
```bash
bash setup.sh                 # starts Postgres, writes .env.local, runs all migrations
```
Then three terminals:
| Terminal | Command | URL |
|---|---|---|
| API | `cd backend && bash run.sh api` | http://localhost:8000 (`/docs` for Swagger) |
| Worker | `cd backend && bash run.sh worker` | — |
| Web | `cd frontend && pnpm dev` | http://localhost:3000 |

---

## First run, end to end
1. Open **http://localhost:3000** → **Sign up** (email + password) → you land on the dashboard.
2. **Upload** a billing PDF. A job appears in `pending`, then `processing` with a live stage
   (`loading_pdf → extracting`), then `completed`.
3. Open the job to see the extracted **billing records**, any **flagged** rows, and the run
   **metrics** (tokens, cost, duration).

## Smoke test & the isolation proof
```bash
# 1. Health (public): expects {"status":"ok","db":"ok"}
curl -s http://localhost:8000/health

# 2. Isolation (the bar that matters): as user A, request user B's job by id, both via the
#    API and directly against the DB as the app role. You must get nothing — a job owned by
#    another user is indistinguishable from one that does not exist (404).
```
The isolation guarantee is exercised automatically by the integration test
[`test_rls_isolation.py`](backend/tests/integration/test_rls_isolation.py), which runs as the
RLS-subject `billing_app` role and asserts that one user cannot read another's job, that an unset
identity is default-denied, and that `WITH CHECK` blocks cross-user inserts. At the HTTP layer a
job the caller does not own returns `404` — indistinguishable from one that does not exist.

## Tests
```bash
cd backend
bash run.sh test tests/unit          # fast, no DB or network
bash run.sh test tests/integration   # requires the local Postgres (setup.sh)
```
Coverage: retry classification, job/extraction service logic (with in-memory fakes), metrics/cost,
JWT verification (unit); RLS cross-user isolation and the full job lifecycle incl. unhappy paths
(integration).

---

## Repository layout
```
backend/        FastAPI API + async worker (Python 3.12, uv-managed)
  app/api/      routes, auth/identity dependencies, response schema
  app/service/  business logic (job lifecycle, extraction, retry policy)
  app/dao/      data access only (SQL lives here)
  app/ai/       agent, tools, prompts, orchestrator, metrics
  app/core/     RLS identity context manager, DB, logging
  alembic/      migrations (own the schema incl. RLS policies)
  tests/        unit + integration
frontend/       Next.js 15 (App Router) + Better Auth + shadcn/ui
docs/           design.md (hand-written), architecture, domain, schema, techstack, frontend
data/           sample PDFs + ground truth (git-ignored; evaluation only)
docker-compose.yml  setup.sh  .env.example  AGENTS.md
```

## Documentation
- **[docs/design.md](docs/design.md)** — the design write-up: auth topology, RLS enforcement,
  agent design, reliability, and an honest accuracy/failure analysis.
- **[docs/architecture.md](docs/architecture.md)** — components, identity flow, queue, extraction.
- **[docs/techstack.md](docs/techstack.md)** — technology choices and rejected alternatives.
- **[AGENTS.md](AGENTS.md)** — how to work in this repo (layout, run/test, conventions).

## References
- PostgreSQL — Row Security Policies: https://www.postgresql.org/docs/16/ddl-rowsecurity.html
- PostgreSQL — `SELECT … FOR UPDATE … SKIP LOCKED`: https://www.postgresql.org/docs/16/sql-select.html#SQL-FOR-UPDATE-SHARE
- RFC 7519 (JWT) / RFC 7517 (JWK Set): https://datatracker.ietf.org/doc/html/rfc7519
- OWASP Top 10 (Broken Access Control): https://owasp.org/Top10/A01_2021-Broken_Access_Control/
- The Twelve-Factor App (config): https://12factor.net/config
- OpenAI Agents SDK (Python): https://openai.github.io/openai-agents-python/
- Better Auth: https://www.better-auth.com/docs
- Next.js App Router: https://nextjs.org/docs/app
