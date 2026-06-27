# AGENTS.md

Guide for an AI coding agent (and any new engineer) working in this repository.
This is a multi-user medical-billing PDF extraction platform: users sign in, upload billing
PDFs, an async worker runs an LLM extraction agent, and results are returned **scoped per-user
by Postgres Row-Level Security**. Read this before changing code, then read `docs/` for depth.

## Read first
1. `ASSIGNMENT.md` — what is being built and why; the grading axes.
2. `docs/architecture.md` — the four processes (web, api, worker, postgres) and how identity
   flows from Better Auth → JWT → API → `SET LOCAL app.user_id` → RLS.
3. `docs/domain.md` + `docs/schema.md` — extraction rules and the output schema. **Read these
   before touching any extraction code.** Work the `data/` sample PDFs against their `_gt.json`
   ground truth by hand first — the model only amplifies a spec you already understand.
4. `.agents/skills/` — repo-specific skill guides: `backend-architecture`, `rls-isolation`,
   `extraction-agent`, `medical-billing-platform`, `shadcn`.

## Repository layout
```
backend/                  Python 3.12 FastAPI API + async worker (uv-managed venv)
  app/
    api/                  HTTP layer: routes/, dependencies/ (auth, token, container), schema/
    service/              Business logic: job_service, extraction_service, retry_policy, container
    dao/                  Data access only: models/ (ORM), pg/job_dao.py (all SQL)
    ai/                   orchestrator.py, agents/extraction|echo, loaders/, prompts/, metrics.py, config.py
    core/                 context_manager.py (RLS identity), database/, common/ (logger, ids, time)
    config/settings.py    pydantic-settings; all env knobs
    worker/loop.py        poll → recover_stalled → claim → process
  alembic/versions/       migrations (Alembic owns DDL; RLS policies live here)
  tests/                  unit/ (no DB/network) + integration/ (needs live Postgres)
  main.py / worker.py     entrypoints      run.sh  (local dev runner)
frontend/                 Next.js 15 (App Router) + Better Auth + shadcn/ui
  app/  components/  lib/  middleware.ts
docs/                     architecture, domain, schema, design (template), techstack, frontend
docker-compose.yml  setup.sh  .env.example
data/                     sample PDFs + ground truth (git-ignored; evaluation only)
```

## How to run
**Docker (full stack, one command):**
```
cp .env.example .env   # set OPENAI_API_KEY and BETTER_AUTH_SECRET
docker compose up --build
```
Web → http://localhost:3000 · API → http://localhost:8000 (`/docs` for Swagger). Compose runs
postgres, api, **two** workers, and web; the api container migrates before serving.

**Local native (Windows-friendly; Postgres still in Docker on :5433):**
```
bash setup.sh          # starts pg, writes .env.local, migrates backend + Better Auth
# then three terminals:
cd backend  && bash run.sh api        # :8000
cd backend  && bash run.sh worker
cd frontend && pnpm dev               # :3000
```
`backend/run.sh` manages an in-project `.venv` via `uv`. Subcommands: `setup | lock | migrate |
api | worker | test | shell`. `.env.local` (gitignored) overrides `.env` for native runs.

## How to test
- Backend unit (fast, no DB): `cd backend && .venv/Scripts/python -m pytest tests/unit -q`
  (or `bash run.sh test tests/unit`).
- Backend integration (needs the local Postgres up): `bash run.sh test tests/integration`.
  These bind a real identity via `identity_scope` and assert RLS isolation end to end.
- Frontend typecheck/build: `cd frontend && pnpm build`.
- Generate the API client types after changing API schemas: `pnpm gen:api` (api must be up).

## Conventions (do not break)
- **Layering:** API (routes) → Service → DAO → Postgres. Routes do HTTP shaping only; all SQL
  lives in `dao/pg/job_dao.py`; business rules live in `service/`. No business logic in routes
  or DAO; no SQL outside the DAO.
- **RLS is the isolation boundary — never bypass it.** The app connects as `billing_app`
  (no owner, no `BYPASSRLS`). Every DB access goes through `ContextManager.session()` /
  `identity_scope(user_id)`, which sets the transaction-local `app.user_id` the policies read
  via `current_setting(...)`. The worker sets `app.is_worker='on'` **only** for queue
  claim/recover; result reads/writes run under the job owner's identity. Adding a new
  user-owned table means adding its RLS policies in the same migration.
- **Identity, never trust app-layer filters alone.** A correct `WHERE user_id=...` is defense
  in depth, not the boundary. The boundary is the DB policy.
- **AI orchestration is hand-written.** OpenAI Agents SDK for the tool-calling loop only. No
  LangChain / LlamaIndex / CrewAI / AutoGen. Control flow, state, and what enters the context
  window each turn must be explicit in `orchestrator.py` / `agents/extraction/`. Be able to
  describe the agent's context window on every turn (system prompt, tools, page index, prior
  tool results).
- **Secrets are server-side only.** No `NEXT_PUBLIC_*` for secrets. `API_BASE_URL` is read at
  request time (runtime config), not baked into the bundle.
- **Migrations own the schema.** Alembic runs as the owner role; the app role gets least-
  privilege grants. Never mutate schema outside a migration.
- **Boundaries are typed** (Pydantic), logs are structured (`structlog`), IDs come from
  `core/common/id`.

## Workflow that built this repo
- Build in **vertical slices** M1→M4 (auth+RLS spine → extraction behind auth → reliability →
  frontend). A smaller system that fully works beats a sprawling one that works nowhere.
- Keep changes small and run `pytest tests/unit` before moving on. Commit incrementally with
  honest messages — the git history is read as signal.
- When extending isolation (tenant-level, cross-tenant sharing, multi-region workers), change
  the **policy + identity plumbing**, not the app filters — see `docs/design.md §9`.
