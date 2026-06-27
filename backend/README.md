# Backend — API + Worker

The Python (FastAPI) extraction backend: an async API and worker over Postgres. This is one
half of the full-stack platform. The web frontend lives in [`../frontend`](../frontend), and
the whole stack is orchestrated from the repo-root `docker-compose.yml`. The full
specification is in [`../ASSIGNMENT.md`](../ASSIGNMENT.md).

## Layout

```
app/
  api/       # FastAPI app, routes, dependencies
  config/    # Settings (pydantic-settings / .env)
  core/      # DB provider, logging, context manager
  dao/       # SQLAlchemy models and DAOs
  models/    # Pydantic output types — extraction.py is the canonical shape
  service/   # Business logic (job lifecycle, extraction, retry policy)
  ai/        # OpenAI Agents SDK agent, tools, prompts, orchestrator, metrics
alembic/     # Schema migrations (run via the container entrypoint)
scripts/     # migrate.sh — runs alembic then exec's the process command
pdfs/        # shared upload volume (mounted into api + worker)
main.py      # API entry (uvicorn)
worker.py    # Background worker loop
Dockerfile   # uv sync + .venv (Python 3.12)
```

## Run

Run the whole stack from the repo root with `docker compose up --build`; see the root
[`README.md`](../README.md). The compose `api` service runs `scripts/migrate.sh` (alembic
`upgrade head`) before starting Uvicorn, then the worker (2 replicas) starts once the API is
healthy. Inside the container everything lives under `/app`, so paths are unchanged from a
flat layout.

## Local development (uv + venv)

To run the backend outside Docker, use the scripted runner [`run.sh`](run.sh). It manages an
in-project virtualenv with [uv](https://docs.astral.sh/uv/) and **never touches system
Python** — every command activates the venv first:

```bash
bash run.sh setup     # uv sync → create/refresh ./.venv and activate it
bash run.sh lock      # regenerate uv.lock after changing dependencies
bash run.sh migrate   # alembic upgrade head
bash run.sh api       # run the API (uvicorn via main.py)
bash run.sh worker    # run the worker loop
bash run.sh test      # run pytest
bash run.sh shell     # open a shell with the venv activated
```

- The virtualenv lives at `backend/.venv` (uv-managed). Each `run.sh` command sources it, so
  `python` / `alembic` / `pytest` resolve from the venv, not system Python.
- If `uv` is not on your PATH, `run.sh` bootstraps it into `backend/.uv-tools` (a throwaway
  tools venv). Both `.venv/` and `.uv-tools/` are git-ignored.
- Env is loaded from the repo-root `.env` (or `.env.example`) so settings see
  `OPENAI_API_KEY` and the two Postgres connection strings.
- Docker uses the same uv toolchain (`Dockerfile` runs `uv sync` into `/app/.venv`), so local
  and container environments match. **Run `bash run.sh lock` whenever you add a dependency**,
  or the frozen Docker build (`uv sync --frozen`) will fail.

## Tests

```bash
bash run.sh test tests/unit          # fast — no DB or network (fakes for DAO/loader/orchestrator)
bash run.sh test tests/integration   # requires the local Postgres from ../setup.sh
```

## Notes

- The API and worker connect as the RLS-enforced application DB role
  (`APP_DB_CONNECTION_STRING`), never the migration/owner role — so Row-Level Security always
  applies. Migrations run as the owner role (`POSTGRES_CONNECTION_STRING`).
- Identity reaches the database via a transaction-local `SET LOCAL app.user_id`; the worker
  additionally sets `app.is_worker` only for the queue claim/recover statements.
- `ExtractionService.process_job` never raises: it records failures on the job and keeps the
  worker loop alive. Transient failures retry with backoff; fatal ones end in `failed`.
