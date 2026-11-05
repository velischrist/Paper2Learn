#!/usr/bin/env bash
# Set up and start Paper2Learn. Usage: ./dev.sh [--mock]
# --mock runs without an API key, using fake content.
set -euo pipefail
cd "$(dirname "$0")"

BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
export BACKEND_PORT

for tool in uv npm; do
  if ! command -v "$tool" >/dev/null; then
    echo "Missing '$tool'. See Prerequisites in README.md." >&2
    exit 1
  fi
done

for port in "$BACKEND_PORT" "$FRONTEND_PORT"; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is in use. Stop what is using it, or set BACKEND_PORT and FRONTEND_PORT." >&2
    exit 1
  fi
done

[ -f backend/.env ] || cp backend/.env.example backend/.env

if [ "${1:-}" = "--mock" ]; then
  export PAPER2LEARN_MOCK_LLM=true
  echo "Mock mode: content is fake and no model is called."
elif [ -z "${OPENROUTER_API_KEY:-}" ] && ! grep -q '^OPENROUTER_API_KEY=.' backend/.env; then
  echo "Add your key to OPENROUTER_API_KEY in backend/.env, or try ./dev.sh --mock" >&2
  exit 1
fi

echo "Installing dependencies..."
(cd backend && uv sync --quiet)
# Generated visuals are test-run in a headless browser before learners see them.
(cd backend && uv run playwright install chromium >/dev/null) ||
  echo "Could not install Chromium. Visuals will use an installed Chrome, or go unchecked."
(cd frontend && npm install --silent --no-fund --no-audit)

(cd backend && exec .venv/bin/uvicorn app.main:app --port "$BACKEND_PORT" --log-level warning) &
backend=$!
(cd frontend && exec node_modules/.bin/vite --port "$FRONTEND_PORT" --strictPort --logLevel warn) &
frontend=$!
trap 'kill "$backend" "$frontend" 2>/dev/null || true' EXIT INT TERM

echo
echo "Paper2Learn is starting at http://localhost:$FRONTEND_PORT"
echo "Press Ctrl+C to stop."
wait
