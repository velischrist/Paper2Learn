#!/usr/bin/env bash
# Start the optional participant study. Ordinary app use remains ./dev.sh.
set -euo pipefail
cd "$(dirname "$0")"

for tool in uv node npm curl; do
  if ! command -v "$tool" >/dev/null; then
    echo "Missing '$tool'. Install uv and Node.js 20+ (with npm), then run this command again." >&2
    echo "uv: https://docs.astral.sh/uv/getting-started/installation/" >&2
    echo "Node: https://nodejs.org/en/download" >&2
    echo "On Windows, run this project inside WSL." >&2
    exit 1
  fi
done
node -e 'if (Number(process.versions.node.split(".")[0]) < 20) { console.error("Node.js 20 or later is required."); process.exit(1); }'
exec uv run --project backend python evaluation/human/launch.py "$@"
