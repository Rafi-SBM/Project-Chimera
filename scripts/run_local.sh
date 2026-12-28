#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if ! command -v uv >/dev/null; then
  echo 'Install uv first: https://docs.astral.sh/uv/getting-started/installation/' >&2
  exit 1
fi
if [ ! -x .venv/bin/python ]; then uv venv --python 3.12 .venv; fi
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python scripts/setup_local.py
.venv/bin/python scripts/prepare_runtime.py
.venv/bin/python -m alembic upgrade head
.venv/bin/python scripts/check_local_model.py
(cd frontend && npm ci && npm run build)
backend_pid=''
frontend_pid=''
cleanup() {
  [ -z "$backend_pid" ] || kill "$backend_pid" 2>/dev/null || true
  [ -z "$frontend_pid" ] || kill "$frontend_pid" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 &
backend_pid=$!
(cd frontend && exec npm start -- --hostname 127.0.0.1 --port 3000) &
frontend_pid=$!
echo 'Project Chimera: http://localhost:3000 — press Ctrl+C to stop.'
wait "$backend_pid" "$frontend_pid"
