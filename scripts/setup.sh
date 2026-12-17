#!/usr/bin/env bash
# One-command setup. Safe to re-run. Never installs system software: it checks and tells you the exact command.
#   ./scripts/setup.sh [--yes] [--skip-models] [--no-password]
set -eu
. "$(dirname "$0")/lib.sh"
cd "$ROOT"
YES=0; SKIP_MODELS=0; NO_PW=0
for a in "$@"; do case "$a" in --yes) YES=1;; --skip-models) SKIP_MODELS=1;; --no-password) NO_PW=1;; -h|--help) sed -n 2,3p "$0"; exit 0;; *) echo "unknown option $a"; exit 2;; esac; done

say "1/6 Checking prerequisites"
missing=0
for t in git uv node pnpm docker ollama curl; do has "$t" || { bad "$t is not installed" "see the README 'Requirements' section"; missing=1; }; done
[ "$missing" -eq 0 ] || exit 1
[[ "$(node -v)" == v22* ]] || { bad "Node 22 needed (found $(node -v))" "macOS: brew install node@22 && brew link --overwrite node@22"; exit 1; }
docker info >/dev/null 2>&1 || { bad "Docker is not running" "start Docker Desktop, then re-run"; exit 1; }
curl -s $(ollama_url)/api/tags >/dev/null 2>&1 || { bad "Ollama is not running" "macOS: brew services start ollama   (or: ollama serve)"; exit 1; }
ok "prerequisites present"

say "2/6 Configuration (.env)"
if [ ! -f .env ]; then
  cp .env.example .env
  # honour port overrides given in the environment (lets a second copy run next to the first)
  for k in POSTGRES_PORT REDIS_PORT API_PORT WEB_PORT; do
    v="${!k:-}"; [ -n "$v" ] && sed -i.bak "s/^$k=.*/$k=$v/" .env
  done
  pg="$(env_get POSTGRES_PORT)"; rd="$(env_get REDIS_PORT)"
  sed -i.bak "s#@localhost:5432/#@localhost:${pg:-5432}/#; s#redis://localhost:6379#redis://localhost:${rd:-6379}#" .env
  rm -f .env.bak; chmod 600 .env
  ok "created .env from .env.example (readable by you only)"
else ok ".env already exists, left as it is"; fi

say "3/6 Database and queue (Docker)"
docker compose up -d --wait postgres redis >/dev/null
ok "Postgres (pgvector) and Redis are up, on 127.0.0.1 only"

say "4/6 Local models (Ollama)"
chat="$(env_or LOCAL_CHAT_MODEL ollama_chat/qwen3:8b)"; chat="${chat#*/}"; embed="$(env_or LOCAL_EMBED_MODEL nomic-embed-text)"
if [ "$SKIP_MODELS" -eq 1 ]; then say "   skipped (--skip-models)"; else
  tags="$(curl -s $(ollama_url)/api/tags)"
  for m in "$chat" "$embed"; do
    if echo "$tags" | grep -q "\"$m\"\|\"$m:latest\""; then ok "$m already pulled"; continue; fi
    if [ "$YES" -eq 0 ]; then printf '   Download %s now (several GB)? [y/N] ' "$m"; read -r ans; [ "${ans:-n}" = "y" ] || { say "   skipped: run 'ollama pull $m' later"; continue; }; fi
    ollama pull "$m"
  done
fi

say "5/6 Dependencies and database schema"
if ! ( cd backend && uv sync -q ); then bad "installing the backend dependencies failed" "read the error above, fix it, and re-run ./scripts/setup.sh"; exit 1; fi
if ! out="$(cd backend && uv run alembic upgrade head 2>&1)"; then
  printf '%s\n' "$out" | tail -15
  bad "the database migration failed" "is Postgres up and DATABASE_URL in .env correct? (make check)"; exit 1
fi
ok "backend ready, database migrated"
if ! ( cd web && pnpm install --silent ); then bad "installing the web dependencies failed" "read the error above and re-run"; exit 1; fi
ok "web ready"

say "6/6 Owner password"
if grep -qE '^OWNER_PASSWORD_HASH=scrypt:' .env; then ok "already set"
elif [ "$NO_PW" -eq 1 ]; then say "   skipped: run 'make password' before first use"
else ( cd backend && uv run python -m app.auth set-password ); fi

echo; ok "Setup finished. Start it with:  make dev   (then open http://localhost:$(env_or WEB_PORT 3000))"
