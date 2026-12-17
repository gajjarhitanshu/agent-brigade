# Shared helpers for the setup scripts. Sourced, never run directly.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
has() { command -v "$1" >/dev/null 2>&1; }
say() { printf '%s\n' "$*"; }
ok()  { printf '✅ %s\n' "$*"; }
bad() { printf '❌ %s\n   → %s\n' "$1" "$2"; }
env_get() { grep -E "^$1=" "$ROOT/.env" 2>/dev/null | head -1 | cut -d= -f2- ; }
env_or() { local v; v="$(env_get "$1")"; printf '%s' "${v:-$2}"; }
ollama_url() { env_or OLLAMA_BASE_URL http://localhost:11434; }
port_busy() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
total_ram_gb() {
  if [ "$(uname)" = "Darwin" ]; then echo $(( $(sysctl -n hw.memsize) / 1073741824 ))
  else awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo 2>/dev/null || echo 0; fi
}
free_disk_gb() {
  if [ "$(uname)" = "Darwin" ]; then df -g "$ROOT" | awk 'NR==2{print $4}'
  else df -BG "$ROOT" | awk 'NR==2{gsub("G","",$4); print $4}'; fi
}
