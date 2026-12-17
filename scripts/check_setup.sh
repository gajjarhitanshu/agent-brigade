#!/usr/bin/env bash
# Verifies this machine is ready. Read-only: changes nothing. Tested on macOS; Linux should work but is untested.
set -u
. "$(dirname "$0")/lib.sh"
cd "$ROOT"
pass=0; fail=0
good() { ok "$1"; pass=$((pass+1)); }
miss() { bad "$1" "$2"; fail=$((fail+1)); }

has git && good "git $(git --version | awk '{print $3}')" || miss "git missing" "install git (macOS: xcode-select --install; Linux: your package manager)"
has uv && good "uv $(uv --version | awk '{print $2}')" || miss "uv missing" "install uv: https://docs.astral.sh/uv/  (macOS: brew install uv)"
if has uv; then uv python find 3.12 >/dev/null 2>&1 && good "Python 3.12 available" || miss "Python 3.12 missing" "uv python install 3.12"; fi
if has node && [[ "$(node -v)" == v22* ]]; then good "node $(node -v)"; else miss "Node 22 needed (found: $(node -v 2>/dev/null || echo none))" "macOS: brew install node@22 && brew link --overwrite node@22   |  or use nvm: nvm install 22"; fi
has pnpm && good "pnpm $(pnpm -v)" || miss "pnpm missing" "corepack enable && corepack prepare pnpm@latest --activate"
if has docker && docker info >/dev/null 2>&1; then good "Docker running"; else miss "Docker not running" "install and open Docker Desktop (or start the Docker daemon)"; fi
docker compose version >/dev/null 2>&1 && good "docker compose available" || miss "docker compose missing" "update Docker Desktop / install the compose plugin"
has ollama && good "ollama installed" || miss "ollama missing" "install from https://ollama.com (macOS: brew install ollama && brew services start ollama)"
if curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
  good "Ollama server running"
  tags="$(curl -s http://localhost:11434/api/tags)"
  chat="$(env_or LOCAL_CHAT_MODEL ollama_chat/qwen3:8b)"; chat="${chat#*/}"; embed="$(env_or LOCAL_EMBED_MODEL nomic-embed-text)"
  echo "$tags" | grep -q "\"$chat\"" && good "model $chat pulled" || miss "model $chat missing (about 5 GB)" "ollama pull $chat"
  echo "$tags" | grep -q "$embed" && good "model $embed pulled" || miss "model $embed missing" "ollama pull $embed"
else
  miss "Ollama server not running" "start it: brew services start ollama  (or run: ollama serve)"
fi

if [ -f .env ]; then
  good ".env exists"
  grep -qE '^LOCAL_CHAT_MODEL=ollama' .env && good "LOCAL_CHAT_MODEL set" || miss "LOCAL_CHAT_MODEL not set" "copy .env.example to .env"
  grep -qE '^OWNER_PASSWORD_HASH=scrypt:' .env && good "owner password set" || miss "owner password not set" "cd backend && uv run python -m app.auth set-password"
  grep -qE '^LANGFUSE_SECRET_KEY=.+' .env && echo "⚠️  Langfuse keys are set; cloud tracing stays OFF unless ALLOW_CLOUD_TRACING=1 (it would send document text to a third party)" || echo "⚪ Cloud tracing off (good: nothing leaves this machine)"
else
  miss ".env missing" "run ./scripts/setup.sh (or copy .env.example to .env)"
fi
{ git check-ignore -q .env 2>/dev/null || grep -qs '^\.env$' .gitignore; } && good ".env is git-ignored" || miss ".env not git-ignored" "echo .env >> .gitignore"

for spec in "API_PORT:8000" "WEB_PORT:3000" "POSTGRES_PORT:5432" "REDIS_PORT:6379"; do
  name="${spec%%:*}"; def="${spec##*:}"; p="$(env_or "$name" "$def")"
  if port_busy "$p"; then echo "⚪ port $p ($name) is in use (fine if it is this app already running; otherwise change $name in .env)"; fi
done

ram=$(total_ram_gb); free=$(free_disk_gb)
[ "$free" -ge 20 ] && good "disk free: ${free} GB" || miss "low disk: ${free} GB" "free at least 20 GB (models alone are about 5.5 GB)"
[ "$ram" -ge 16 ] && good "RAM: ${ram} GB" || echo "⚠️  RAM: ${ram} GB. The 8B local model wants about 16 GB; expect it to be slow or fail with less."

echo; echo "Passed: $pass   Failed: $fail"
[ "$fail" -eq 0 ] && echo "🎉 Ready." || exit 1
