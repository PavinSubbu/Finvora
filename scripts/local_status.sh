#!/usr/bin/env bash
# Report status for the local Cloud Expense Tracker instance without mutating data.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE_DIR="${ASTRA_STATE_DIR:-/tmp/opencode}"
PID_FILE="${ASTRA_PID_FILE:-$STATE_DIR/cloud-expense-local.pid}"
META_FILE="${ASTRA_META_FILE:-$STATE_DIR/cloud-expense-local.meta}"
VENV_PYTHON="$ROOT/.venv/bin/python"

is_project_process() {
  local pid="$1"
  [[ -n "$pid" && -r "/proc/$pid/cmdline" ]] || return 1
  local cmd cwd
  cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
  [[ "$cmd" == *"$ROOT/wsgi.py"* || ( "$cwd" == "$ROOT" && "$cmd" == *"wsgi.py"* ) ]]
}

if [[ ! -f "$PID_FILE" ]]; then
  echo "App: not running (no PID file)"
  exit 1
fi
PID="$(cat "$PID_FILE" 2>/dev/null || true)"
if ! [[ "$PID" =~ ^[0-9]+$ ]] || ! kill -0 "$PID" 2>/dev/null || ! is_project_process "$PID"; then
  echo "App: not running (stale PID file: $PID_FILE)"
  exit 1
fi

URL="http://127.0.0.1:5000"
DB_PATH="unknown"
LOG_FILE="unknown"
OLLAMA_CONFIG="http://127.0.0.1:11434"
if [[ -f "$META_FILE" ]]; then
  # Read only whitelisted keys from the launcher metadata.
  URL="$(grep '^URL=' "$META_FILE" | head -n1 | cut -d= -f2- || echo "$URL")"
  DB_PATH="$(grep '^DB_PATH=' "$META_FILE" | head -n1 | cut -d= -f2- || echo "$DB_PATH")"
  LOG_FILE="$(grep '^LOG_FILE=' "$META_FILE" | head -n1 | cut -d= -f2- || echo "$LOG_FILE")"
fi

echo "App: running (PID $PID) at $URL"
echo "Isolated SQLite: $DB_PATH"
echo "Log: $LOG_FILE"
echo "Cloud AI: disabled (enforced by start_local.sh)"

if [[ -x "$VENV_PYTHON" ]] && "$VENV_PYTHON" - "$URL/healthz" <<'PY' >/dev/null 2>&1
import json, sys, urllib.request
with urllib.request.urlopen(sys.argv[1], timeout=2) as resp:
    data = json.loads(resp.read().decode("utf-8"))
assert resp.status == 200 and data.get("connection") == "healthy"
PY
then
  echo "Health: healthy"
else
  echo "Health: unavailable"
fi

if command -v curl >/dev/null 2>&1 && curl -fsS -m 2 "${OLLAMA_BASE_URL:-http://127.0.0.1:11434}/api/tags" >/dev/null 2>&1; then
  echo "Ollama: reachable at ${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
else
  echo "Ollama: unavailable (ASTRA falls back to offline rules)"
fi
