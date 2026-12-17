#!/usr/bin/env bash
# Stops what ./scripts/dev.sh started (only those processes), leaves Docker and Ollama alone.
. "$(dirname "$0")/lib.sh"
PIDS="$ROOT/logs/pids"
[ -s "$PIDS" ] || { echo "Nothing recorded as running."; exit 0; }
while read -r pid name; do
  # kill the process and its children (uv/pnpm spawn the real server as a child)
  pkill -P "$pid" 2>/dev/null; kill "$pid" 2>/dev/null && echo "stopped $name" || echo "$name was not running"
done < "$PIDS"
: > "$PIDS"
