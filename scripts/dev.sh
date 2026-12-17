#!/usr/bin/env bash
# Starts API, worker and web in the background. Logs: logs/*.log. Stop with ./scripts/stop.sh
set -eu
. "$(dirname "$0")/lib.sh"
cd "$ROOT"
[ -f .env ] || { bad ".env missing" "run ./scripts/setup.sh first"; exit 1; }
mkdir -p logs; PIDS="$ROOT/logs/pids"
any_alive() { [ -s "$PIDS" ] && while read -r p _; do kill -0 "$p" 2>/dev/null && return 0; done < "$PIDS"; return 1; }
if any_alive; then echo "Already running (see logs/pids). Run ./scripts/stop.sh first."; exit 1; fi
: > "$PIDS"
API_PORT="$(env_or API_PORT 8000)"; WEB_PORT="$(env_or WEB_PORT 3000)"
docker compose up -d --wait postgres redis >/dev/null
if ! out="$(cd backend && uv run alembic upgrade head 2>&1)"; then printf '%s\n' "$out" | tail -12; bad "database migration failed" "see above; check DATABASE_URL in .env"; exit 1; fi
grep -qE '^OWNER_PASSWORD_HASH=scrypt:' .env || echo "⚠️  No owner password yet: run 'make password' or you cannot log in."

start() { # name, dir, command...
  local name="$1" dir="$2"; shift 2
  # exec + redirections inside the background subshell: the server owns the log file and NOTHING keeps our stdout/stderr
  # open, so `make dev | tee x` or a CI step returns as soon as the script ends
  ( cd "$dir" && exec nohup "$@" > "$ROOT/logs/$name.log" 2>&1 < /dev/null ) &
  echo "$! $name" >> "$PIDS"
}
start api backend env WEB_ORIGIN="http://localhost:$WEB_PORT" uv run uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT"
start worker backend uv run arq app.worker.WorkerSettings
start web web env NEXT_PUBLIC_API_URL="http://localhost:$API_PORT" pnpm exec next dev -H 127.0.0.1 -p "$WEB_PORT"

printf 'Starting'; for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$API_PORT/health" >/dev/null 2>&1 && break; printf '.'; sleep 1; done; echo
curl -sf "http://127.0.0.1:$API_PORT/health" >/dev/null && ok "API    http://localhost:$API_PORT" || bad "API did not start" "see logs/api.log"
for _ in $(seq 1 40); do curl -sf -o /dev/null "http://127.0.0.1:$WEB_PORT/login" && break; sleep 1; done
curl -sf -o /dev/null "http://127.0.0.1:$WEB_PORT/login" && ok "Web    http://localhost:$WEB_PORT   <- open this" || bad "Web did not start" "see logs/web.log"
ok "Worker (one only: it enforces the queue)  logs: logs/worker.log"
