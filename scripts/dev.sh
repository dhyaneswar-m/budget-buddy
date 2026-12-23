#!/usr/bin/env bash
# Budget Buddy — macOS / Linux no-Docker development runner
# Usage: ./scripts/dev.sh
# Starts FastAPI (127.0.0.1:8000) and Vite (127.0.0.1:5173) cleanly.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$REPO_ROOT/backend"
FRONTEND_DIR="$REPO_ROOT/frontend"
VENV_PYTHON="$BACKEND_DIR/.venv/bin/python"

if [[ ! -f "$REPO_ROOT/.env" ]]; then
  cp "$REPO_ROOT/.env.example" "$REPO_ROOT/.env"
  echo "Created .env from .env.example (LLM_ENABLED=false, offline mode)."
fi

if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "Creating Python virtual environment..."
  python3 -m venv "$BACKEND_DIR/.venv"
fi

echo "Checking backend dependencies..."
"$VENV_PYTHON" -m pip install -q -r "$BACKEND_DIR/requirements.lock"

echo "Running database migrations..."
(cd "$BACKEND_DIR" && "$VENV_PYTHON" -m alembic upgrade head)

if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
  echo "Installing frontend dependencies..."
  (cd "$FRONTEND_DIR" && npm ci)
fi

cleanup() {
  if [[ -n "${BACKEND_PID:-}" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "Starting Budget Buddy API on http://127.0.0.1:8000 ..."
(cd "$BACKEND_DIR" && "$VENV_PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload) &
BACKEND_PID=$!

echo "Starting Budget Buddy UI on http://127.0.0.1:5173 ..."
(cd "$FRONTEND_DIR" && npm run dev)
