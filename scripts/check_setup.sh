#!/usr/bin/env bash
# Verifies the Mac is ready for development. Read-only: changes nothing.
set -u
pass=0; fail=0
ok()  { echo "✅ $1"; pass=$((pass+1)); }
bad() { echo "❌ $1  →  $2"; fail=$((fail+1)); }
has() { command -v "$1" >/dev/null 2>&1; }

has git   && ok "git $(git --version | awk '{print $3}')" || bad "git missing" "brew install git"
has gh    && (gh auth status >/dev/null 2>&1 && ok "GitHub CLI logged in" || bad "gh not logged in" "gh auth login") || bad "gh missing" "brew install gh"
has uv    && ok "uv $(uv --version | awk '{print $2}')" || bad "uv missing" "brew install uv"
uv python find 3.12 >/dev/null 2>&1 && ok "Python 3.12 available" || bad "Python 3.12 missing" "uv python install 3.12"
has node  && [[ "$(node -v)" == v22* ]] && ok "node $(node -v)" || bad "Node 22 missing" "brew install node@22 && brew link --overwrite node@22"
has pnpm  && ok "pnpm $(pnpm -v)" || bad "pnpm missing" "corepack enable && corepack prepare pnpm@latest --activate"
has docker && docker info >/dev/null 2>&1 && ok "Docker running" || bad "Docker not running" "install/open Docker Desktop"
docker compose version >/dev/null 2>&1 && ok "docker compose available" || bad "docker compose missing" "update Docker Desktop"
has ollama && ok "ollama installed" || bad "ollama missing" "brew install ollama && brew services start ollama"
curl -s http://localhost:11434/api/tags >/dev/null 2>&1 && ok "Ollama server running" || bad "Ollama server not running" "brew services start ollama"
curl -s http://localhost:11434/api/tags | grep -q '"qwen3:8b"' && ok "model qwen3:8b pulled" || bad "qwen3:8b missing" "ollama pull qwen3:8b"
curl -s http://localhost:11434/api/tags | grep -q 'nomic-embed-text' && ok "model nomic-embed-text pulled" || bad "nomic-embed-text missing" "ollama pull nomic-embed-text"

if [ -f .env ]; then
  ok ".env exists"
  grep -qE '^GEMINI_API_KEY=.{20,}' .env && ok "GEMINI_API_KEY set" || bad "GEMINI_API_KEY empty" "get key at aistudio.google.com"
  grep -qE '^GEMINI_MODEL=gemini/[a-z0-9.-]+$' .env && ok "GEMINI_MODEL set" || bad "GEMINI_MODEL not set" "copy Flash model id from AI Studio"
  grep -qE '^LANGFUSE_SECRET_KEY=.+' .env && ok "Langfuse keys set (optional)" || echo "⚪ Langfuse keys not set (optional)"
else
  bad ".env missing" "create it from DEVELOP.md section 3.3"
fi
grep -qs '^\.env$' .gitignore && ok ".env is git-ignored" || bad ".env not in .gitignore" "echo .env >> .gitignore"

mem_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
free_gb=$(df -g . | awk 'NR==2{print $4}')
[ "$free_gb" -ge 20 ] && ok "disk free: ${free_gb} GB" || bad "low disk: ${free_gb} GB" "free at least 20 GB"
echo "ℹ️  RAM: ${mem_gb} GB"

echo; echo "Passed: $pass   Failed: $fail"
[ "$fail" -eq 0 ] && echo "🎉 Phase 0 setup complete." || exit 1
