#!/usr/bin/env bash
#
# Local development runner for the backend, using uv + an in-project virtualenv (./.venv).
#
# Usage:
#   bash run.sh setup     # create/update ./.venv from uv.lock (uv sync)
#   bash run.sh lock      # regenerate uv.lock from pyproject.toml
#   bash run.sh migrate   # alembic upgrade head (owner/migration role)
#   bash run.sh seed      # seed the demo account (idempotent; needs Postgres + auth tables)
#   bash run.sh api       # run the FastAPI app (uvicorn via main.py)
#   bash run.sh worker    # run the background worker loop
#   bash run.sh test      # run pytest
#   bash run.sh shell     # spawn a shell inside the uv venv
#
# Environment is loaded from the repo-root .env (falling back to .env.example) so the
# settings layer sees OPENAI_API_KEY, the two Postgres connection strings, etc.
#
# uv is used (matching the Dockerfile). If uv is not on PATH it is bootstrapped into a
# local ./.uv-tools venv via pip — nothing is installed into the system/main Python.

set -euo pipefail

# Always operate from the backend/ directory (where pyproject.toml lives).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

REPO_ROOT="$(cd .. && pwd)"
UV="${UV:-uv}"

log() { printf '\033[1;34m[run]\033[0m %s\n' "$*"; }
err() { printf '\033[1;31m[run:error]\033[0m %s\n' "$*" >&2; }

ensure_uv() {
  # Prefer uv on PATH; otherwise install a PREBUILT uv binary into ./.uv-tools via the
  # official installer (no compilation, no system Python). We never use `pip install uv`,
  # which can fall back to building uv from Rust source on unusual interpreters (e.g. MinGW).
  if command -v "$UV" >/dev/null 2>&1; then
    return
  fi
  local boot="$SCRIPT_DIR/.uv-tools"
  _find_uv_bin() {
    local c
    for c in "$boot/uv" "$boot/bin/uv" "$boot/uv.exe" "$boot/bin/uv.exe"; do
      if [[ -x "$c" ]]; then UV="$c"; return 0; fi
    done
    return 1
  }
  if _find_uv_bin; then return; fi

  log "uv not found; installing a prebuilt uv into ./.uv-tools (official installer) ..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$boot" UV_NO_MODIFY_PATH=1 sh
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$boot" UV_NO_MODIFY_PATH=1 sh
  else
    err "Need curl or wget to install uv. See https://docs.astral.sh/uv/getting-started/installation/"
    exit 1
  fi

  if ! _find_uv_bin; then
    err "uv installation did not produce a binary under $boot"
    exit 1
  fi
}

load_env() {
  # Export variables from the repo-root .env (or .env.example) for local runs.
  local env_file=""
  if [[ -f "$REPO_ROOT/.env" ]]; then
    env_file="$REPO_ROOT/.env"
  elif [[ -f "$REPO_ROOT/.env.example" ]]; then
    env_file="$REPO_ROOT/.env.example"
    log "No .env found; loading defaults from .env.example"
  fi
  if [[ -n "$env_file" ]]; then
    set -a
    # shellcheck disable=SC1090
    source "$env_file"
    set +a
  fi
  # Local-only overrides for native (non-compose) runs — e.g. pointing the connection
  # strings at a localhost Postgres instead of the docker-compose `postgres` host. Sourced
  # AFTER .env so these values win. Written by ../setup.sh; gitignored.
  if [[ -f "$REPO_ROOT/.env.local" ]]; then
    set -a
    # shellcheck disable=SC1090
    source "$REPO_ROOT/.env.local"
    set +a
  fi
}

activate_venv() {
  # Ensure the uv-managed ./.venv exists, then activate it so plain `python` / `alembic` /
  # `pytest` resolve from the venv. Handles POSIX (.venv/bin) and Windows (.venv/Scripts).
  if [[ ! -d .venv ]]; then
    log "No ./.venv yet; creating it with uv sync ..."
    "$UV" sync
  fi
  if [[ -f .venv/bin/activate ]]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
  elif [[ -f .venv/Scripts/activate ]]; then
    # shellcheck disable=SC1091
    source .venv/Scripts/activate
  else
    err "Could not find an activate script under ./.venv"
    exit 1
  fi
  log "venv active: $(python --version 2>&1) (${VIRTUAL_ENV:-?})"
}

cmd_setup() {
  ensure_uv
  log "Syncing dependencies into ./.venv ..."
  "$UV" sync
  activate_venv
  log "Ready. The venv is active; activate manually with:  source .venv/bin/activate"
}

cmd_lock() {
  ensure_uv
  "$UV" lock
}

cmd_migrate() {
  ensure_uv
  activate_venv
  load_env
  alembic upgrade head
}

cmd_seed() {
  ensure_uv
  activate_venv
  load_env
  python -m app.scripts.seed_demo
}

cmd_api() {
  ensure_uv
  activate_venv
  load_env
  python main.py
}

cmd_worker() {
  ensure_uv
  activate_venv
  load_env
  python worker.py
}

cmd_test() {
  ensure_uv
  activate_venv
  load_env
  pytest "$@"
}

cmd_shell() {
  ensure_uv
  activate_venv
  load_env
  exec "${SHELL:-bash}"
}

usage() {
  sed -n '3,18p' "${BASH_SOURCE[0]}"
}

main() {
  local cmd="${1:-setup}"
  shift || true
  case "$cmd" in
    setup)   cmd_setup ;;
    lock)    cmd_lock ;;
    migrate) cmd_migrate ;;
    seed)    cmd_seed ;;
    api)     cmd_api ;;
    worker)  cmd_worker ;;
    test)    cmd_test "$@" ;;
    shell)   cmd_shell ;;
    -h | --help | help) usage ;;
    *) err "Unknown command: $cmd"; usage; exit 1 ;;
  esac
}

main "$@"

