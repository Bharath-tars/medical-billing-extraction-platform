---
name: medical-billing-platform
description: 'Project conventions and guardrails for the Medical Billing Extraction Platform take-home. USE WHEN working anywhere in this repo — planning, implementing milestones (M1 auth+RLS, M2 extraction, M3 reliability, M4 frontend), wiring docker-compose, choosing an OpenAI model, persisting job metrics, or preparing the submission (design.md, AGENTS.md, commits). Routes to the focused skills: backend-architecture, rls-isolation, extraction-agent. Read this first before changing code.'
---

# Medical Billing Extraction Platform — Working Guide

Authoritative source docs: [README.md](../../../README.md),
[ASSIGNMENT.md](../../../ASSIGNMENT.md), [docs/context.md](../../../docs/context.md),
[docs/domain.md](../../../docs/domain.md), [docs/schema.md](../../../docs/schema.md),
[docs/design.md](../../../docs/design.md). When this skill and a source doc disagree, the
source doc wins — update this skill.

## What the system is

Multi-user platform: a Next.js + Better Auth frontend where authenticated users upload
medical billing PDFs; a FastAPI API + async worker extract structured billing records with
an LLM agent; **Postgres Row-Level Security enforces per-user isolation at the DB layer**.
The whole stack boots with one `docker compose up`. Starter ships stubbed
(`NotImplementedError`); the work is to implement it.

## Sister skills — load the right one

| Task area | Skill |
|---|---|
| API routes, services, DAOs, layering, migrations, tests | **backend-architecture** |
| Auth, RLS policies, DB roles, identity propagation, worker identity | **rls-isolation** |
| AI agent/tool/prompt design, OpenAI model choice, domain extraction rules, metrics | **extraction-agent** |

## Milestones (build in order)

1. **M1 (core)** — Better Auth sign-up/sign-in → protected page reads user-scoped data with
   RLS. Unauthenticated gets nothing.
2. **M2 (core)** — upload PDF → job owned by user → 2 workers claim safely → extraction runs
   → result persisted under the correct DB identity → owner-only read via RLS.
3. **M3 (stretch)** — retries+backoff, crash recovery for stalled jobs, content-based result
   caching + bypass flag, live `/jobs/active`.
4. **M4 (stretch)** — Next.js dashboard: job list w/ status, completed extraction, flagged
   records surfaced.

A smaller system that fully works through M2 beats a sprawling one that works nowhere.

## Non-negotiable constraints

- **RLS is real**, not app-layer filtering. App + worker connect as an RLS-subject role,
  never the owner/`BYPASSRLS` role. See **rls-isolation**.
- **Required stack:** Next.js, Better Auth, the provided FastAPI worker stack, Postgres+RLS.
- **No LLM orchestration frameworks** (LangChain, LlamaIndex, CrewAI, AutoGen). OpenAI Agents
  SDK for the tool loop is fine; orchestration/state is hand-written.
- **Model:** use the `gpt-5.4` family (`gpt-5.4`, `gpt-5.4-mini`, `gpt-5.4-nano`). **Never
  `gpt-5.4-pro` or any `-pro` variant.** Keep calls modest; prefer offline work first.
- **API contract is fixed** — never rename/remove the `/jobs` and `/health` endpoints.
- **`docker compose up` must stay green.** Broken startup zeroes the affected milestones.

## Architecture & config decisions (rationale in [docs/techstack.md](../../../docs/techstack.md))

- **Modular service-oriented, NOT microservices.** Keep the four Compose services (`web`,
  `api`, `worker`×2, `postgres`) sharing **one** RLS Postgres. Do not split into per-service
  databases — RLS isolation must live in a single DB. Scale the worker via Compose `replicas`,
  not by adding services. Note future split seams (queue, worker pool) but don't build them.
- **Runtime config, not build-time args.** Read configuration at runtime so one built image
  runs in any environment. Frontend: do **not** use `NEXT_PUBLIC_*` build-time inlining for
  environment-varying values — read `process.env` at request time on the server (Route
  Handlers / Server Actions / Server Components) and serve any public value from a runtime
  server endpoint. Backend reads env via pydantic-settings at start; Docker injects env via
  Compose `env_file`/`environment`.
- **Secrets are server-side only.** `OPENAI_API_KEY`, `BETTER_AUTH_SECRET`, DB credentials,
  and the app DB connection string load and stay on the server (FastAPI + Next.js server
  runtime). Never `NEXT_PUBLIC_`-prefix them, return them to the browser, or log them
  client-side. The browser holds only the `httpOnly` session cookie and calls same-origin
  server routes; privileged calls (DB, OpenAI, FastAPI) happen server-side.

## Fixed API contract

| Method | Path | Notes |
|---|---|---|
| `POST` | `/jobs` | multipart PDF; job owned by caller; optional cache-bypass flag; same-user content match may return a cached completed job. |
| `GET` | `/jobs` | caller's jobs; optional `?status=`. |
| `GET` | `/jobs/active` | caller's processing jobs as a list; never cached. |
| `GET` | `/jobs/{job_id}` | full detail; another user's job is indistinguishable from not-found. |
| `DELETE` | `/jobs/{job_id}` | cancel pending; `409` if processing/completed. |
| `GET` | `/health` | public; `{ "status": "ok", "db": "ok" }`, live DB check. |

Every job payload carries metrics: `token_usage` (`input`/`output`/`total`), `cost_usd`,
`processing_duration_seconds` — JSON `null` until known. Lifecycle:
`pending → processing → completed | failed`; `pending → cancelled`. A job that reaches
`processing` must never silently revert to `pending`.

## Submission discipline

- Commit **incrementally** with honest messages; never squash to one commit; keep `.git/`.
- [docs/design.md](../../../docs/design.md) is **hand-written** (defended live at the
  debrief), not AI-generated. Paste the **Paxel** report URL into it.
- Maintain a root **`AGENTS.md`** (layout, run/test, conventions, workflow).
- Add Alembic migrations for every schema change, **including RLS policies + the app role**.
- Tests: core extraction logic + ≥1 end-to-end lifecycle test with an unhappy path.

## Before writing extraction code

Read [docs/domain.md](../../../docs/domain.md) and do a manual pass over each sample PDF in
[data/](../../../data) against its `doc_0NN_gt.json` ground truth. Note: ground-truth JSON is
camelCase (`treatmentDate`), the Pydantic models are snake_case (`treatment_date`) — map
between them when scoring.
