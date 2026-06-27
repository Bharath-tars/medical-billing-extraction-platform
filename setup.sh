#!/usr/bin/env bash
#
# One-shot LOCAL setup (no docker-compose) for the Medical Billing Extraction Platform.
#
# What it does (safe to re-run / idempotent):
#   1. Starts an isolated Postgres in Docker on host port 5433 — only the DB uses Docker.
#   2. Writes local-only env override files (.env.local) that point everything at localhost.
#   3. Installs backend deps (uv) and frontend deps (pnpm).
#   4. Runs BOTH schema migrations:
#        - backend Alembic  -> `jobs` table + RLS policies + the RLS-subject `billing_app` role
#        - Better Auth CLI  -> `user` / `session` / `account` / `verification` / `jwks` tables
#
# There is NO data-seeding step in this project: users are created by signing up in the app
# and jobs are created by uploading PDFs. (The data/ folder is evaluation ground-truth, not
# database seed data.)
#
# When it finishes it prints the commands to start the three servers.
#
# Override defaults via env, e.g.:   PG_PORT=5544 bash setup.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

# ---- configuration (override via environment) --------------------------------
PG_CONTAINER="${PG_CONTAINER:-billing-local-pg}"
PG_PORT="${PG_PORT:-5433}"
PG_USER="${PG_USER:-billing}"
PG_PASSWORD="${PG_PASSWORD:-billing}"
PG_DB="${PG_DB:-billing}"
APP_ROLE="billing_app"   # created by the Alembic migration; its password equals the role name

OWNER_DSN="postgresql+asyncpg://${PG_USER}:${PG_PASSWORD}@localhost:${PG_PORT}/${PG_DB}"
APP_DSN="postgresql+asyncpg://${APP_ROLE}:${APP_ROLE}@localhost:${PG_PORT}/${PG_DB}"
NODE_DSN="postgresql://${PG_USER}:${PG_PASSWORD}@localhost:${PG_PORT}/${PG_DB}"

log()  { printf '\033[1;34m[setup]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[setup:warn]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[setup:error]\033[0m %s\n' "$*" >&2; exit 1; }

# ---- prerequisites -----------------------------------------------------------
command -v docker >/dev/null 2>&1 || die "docker is required to run the local Postgres."
command -v pnpm   >/dev/null 2>&1 || die "pnpm is required for the frontend."
[[ -f .env ]] || warn "No repo-root .env found — copy .env.example to .env and set OPENAI_API_KEY + BETTER_AUTH_SECRET first."

# ---- 1. Postgres -------------------------------------------------------------
if docker ps -a --format '{{.Names}}' | grep -qx "$PG_CONTAINER"; then
  log "Starting existing Postgres container '$PG_CONTAINER' ..."
  docker start "$PG_CONTAINER" >/dev/null
else
  log "Creating Postgres container '$PG_CONTAINER' on host port ${PG_PORT} ..."
  docker run -d --name "$PG_CONTAINER" \
    -e POSTGRES_USER="$PG_USER" -e POSTGRES_PASSWORD="$PG_PASSWORD" -e POSTGRES_DB="$PG_DB" \
    -p "${PG_PORT}:5432" postgres:16-alpine >/dev/null
fi

log "Waiting for Postgres to accept connections ..."
for i in $(seq 1 30); do
  if docker exec "$PG_CONTAINER" pg_isready -U "$PG_USER" -d "$PG_DB" >/dev/null 2>&1; then
    log "Postgres ready."
    break
  fi
  [[ $i -eq 30 ]] && die "Postgres did not become ready in time."
  sleep 1
done

# ---- 2. Local env overrides --------------------------------------------------
# These *.env.local files are gitignored and only used by native (non-compose) runs.
# The compose PDF mount (/app/pdfs) doesn't exist on the host, so native runs must point the
# API/worker at a real local dir. Use a NATIVE path (drive-letter on Windows) — Python's
# pathlib misreads MinGW-style "/f/..." paths as drive-relative.
PDF_DIR="$ROOT/backend/pdfs"
mkdir -p "$PDF_DIR"
if command -v cygpath >/dev/null 2>&1; then
  PDF_MOUNT_NATIVE="$(cygpath -m "$PDF_DIR")"
elif [[ "$(uname -s)" == MINGW* || "$(uname -s)" == MSYS* ]]; then
  PDF_MOUNT_NATIVE="$(cd "$PDF_DIR" && pwd -W)"
else
  PDF_MOUNT_NATIVE="$PDF_DIR"
fi

log "Writing ./.env.local (backend native-run DB + PDF overrides) ..."
cat > .env.local <<EOF
# Local native-run overrides — sourced by backend/run.sh AFTER .env so they win.
# Points the API/worker/migrations at the dedicated localhost Postgres from setup.sh.
POSTGRES_CONNECTION_STRING=${OWNER_DSN}
APP_DB_CONNECTION_STRING=${APP_DSN}
# Native-run PDF storage: the compose path /app/pdfs doesn't exist on the host.
PDF_MOUNT_PATH=${PDF_MOUNT_NATIVE}
EOF

log "Writing ./frontend/.env.local (Next.js + Better Auth) ..."
{
  if [[ -f .env ]]; then
    grep -E '^(BETTER_AUTH_SECRET|BETTER_AUTH_URL|API_BASE_URL)=' .env || true
  fi
  echo "DATABASE_URL=${NODE_DSN}"
} > frontend/.env.local
grep -q '^BETTER_AUTH_SECRET=' frontend/.env.local \
  || warn "BETTER_AUTH_SECRET not found in .env — sign-in/up will fail until you set it."

# ---- 3. Backend deps + Alembic migration (owner role) ------------------------
log "Installing backend dependencies (uv sync) ..."
( cd backend && bash run.sh setup )
log "Running backend migrations (Alembic: jobs table, RLS policies, billing_app role) ..."
( cd backend && bash run.sh migrate )

# ---- 4. Frontend deps + Better Auth migration --------------------------------
log "Installing frontend dependencies (pnpm) ..."
( cd frontend && pnpm install )
log "Running Better Auth migration (user/session/account/verification/jwks) ..."
( cd frontend && set -a && source .env.local && set +a && pnpm auth:migrate )

# ---- 5. Demo account (idempotent) -------------------------------------------
# Seeds demo@billing.dev + a few completed/failed jobs so the dashboard shows real activity
# on first run. Needs only Postgres + the auth tables (just migrated above).
log "Seeding demo account (demo@billing.dev) ..."
( cd backend && bash run.sh seed ) || warn "Demo seed skipped (re-run later with: cd backend && bash run.sh seed)"

# ---- done --------------------------------------------------------------------
log "Done."
cat <<EOF

Start the stack in three terminals:

  Terminal 1 — API (:8000)        cd backend  && bash run.sh api
  Terminal 2 — worker             cd backend  && bash run.sh worker
  Terminal 3 — frontend (:3000)   cd frontend && pnpm dev

Then open http://localhost:3000 — sign up, or use the demo account:
  email: demo@billing.dev    password: Demo1234!   (already has processed documents)

Postgres runs in Docker as '${PG_CONTAINER}' on host port ${PG_PORT}.
  stop:  docker stop ${PG_CONTAINER}
  reset: docker rm -f ${PG_CONTAINER}   (then re-run: bash setup.sh)
EOF
