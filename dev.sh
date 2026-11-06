#!/usr/bin/env bash
# Set up and start Paper2Learn. Usage: ./dev.sh [--mock]
# --mock runs without an API key, using fake content.
set -euo pipefail
cd "$(dirname "$0")"

BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
export BACKEND_PORT

for tool in uv node npm curl; do
  if ! command -v "$tool" >/dev/null; then
    echo "Missing '$tool'. See Quick start in README.md." >&2
    exit 1
  fi
done

# A command can be on PATH yet fail to launch (for example, a stale Homebrew
# Node linked against a removed ICU library). Catch that before installing or starting anything.
if ! node -e 'if (Number(process.versions.node.split(".")[0]) < 20) { console.error("Paper2Learn requires Node.js 20 or later; found " + process.version); process.exit(1); }'; then
  echo "Cannot use Node at $(command -v node). See Quick start in README.md." >&2
  exit 1
fi
if ! npm --version >/dev/null; then
  echo "Cannot run npm at $(command -v npm). See Quick start in README.md." >&2
  exit 1
fi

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

backend=""
frontend=""
cleanup() {
  [ -z "$backend" ] || kill "$backend" 2>/dev/null || true
  [ -z "$frontend" ] || kill "$frontend" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

wait_for_server() {
  local name="$1" pid="$2" url="$3" deadline=$((SECONDS + 30))
  while [ "$SECONDS" -lt "$deadline" ]; do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "$name stopped during startup. Check the error above." >&2
      return 1
    fi
    if curl --noproxy '*' --silent --fail --output /dev/null \
      --connect-timeout 1 --max-time 2 "$url"; then
      return 0
    fi
    sleep 0.2
  done
  echo "$name did not become ready within 30 seconds. Check the error above." >&2
  return 1
}

echo "Starting backend..."
(cd backend && exec .venv/bin/uvicorn app.main:app --port "$BACKEND_PORT" --log-level warning) &
backend=$!
# FastAPI finishes database setup before serving this local, read-only endpoint.
wait_for_server "Backend" "$backend" "http://127.0.0.1:$BACKEND_PORT/openapi.json"

(cd frontend && exec node_modules/.bin/vite --port "$FRONTEND_PORT" --strictPort --logLevel warn) &
frontend=$!
wait_for_server "Frontend" "$frontend" "http://localhost:$FRONTEND_PORT/"

echo
echo "Paper2Learn is ready at http://localhost:$FRONTEND_PORT"
echo "Press Ctrl+C to stop."
# macOS ships Bash 3.2, which has no `wait -n`. Stop both servers if either exits.
while true; do
  if ! kill -0 "$backend" 2>/dev/null; then
    echo "Backend stopped. Check the error above, then restart ./dev.sh." >&2
    exit 1
  fi
  if ! kill -0 "$frontend" 2>/dev/null; then
    echo "Frontend stopped. Check the error above, then restart ./dev.sh." >&2
    exit 1
  fi
  sleep 1
done
