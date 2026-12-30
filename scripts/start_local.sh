#!/usr/bin/env bash
# Safe local development launcher for Cloud Expense Tracker / ASTRA.
#
# - Development only: refuses production / Render environments.
# - Uses an isolated SQLite database, never the repository expenses.db.
# - Forces cloud AI off; local Ollama is optional and checked without failing.
# - Applies reversible Flask-Migrate migrations and preserves existing data.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="$ROOT/.venv/bin/python"
VENV_FLASK="$ROOT/.venv/bin/flask"
STATE_DIR="${ASTRA_STATE_DIR:-/tmp/opencode}"
PID_FILE="${ASTRA_PID_FILE:-$STATE_DIR/cloud-expense-local.pid}"
META_FILE="${ASTRA_META_FILE:-$STATE_DIR/cloud-expense-local.meta}"
LOG_FILE="${ASTRA_LOG_FILE:-$STATE_DIR/cloud-expense-local.log}"

refuse() {
  echo "REFUSED: $*" >&2
  exit 2
}

# ---- Production refusal ----------------------------------------------------
if [[ "${APP_ENV:-development}" == "production" || "${RENDER:-}" =~ ^(1|true|yes|on)$ ]]; then
  refuse "start_local.sh is for local development only and will not start in production."
fi
if [[ -n "${RENDER_SERVICE_ID:-}" || -n "${RENDER_EXTERNAL_URL:-}" ]]; then
  refuse "Render environment detected. Use the production deployment process instead."
fi

# ---- Isolated SQLite validation -------------------------------------------
DB_PATH="${LOCAL_DB_PATH:-$STATE_DIR/cloud-expense-local.db}"
if [[ -z "${DATABASE_URL:-}" ]]; then
  export DATABASE_URL="sqlite:///$DB_PATH"
else
  case "$DATABASE_URL" in
    sqlite:///*) ;;
    *) refuse "DATABASE_URL must be an isolated sqlite:/// path for local development." ;;
  esac
  DB_PATH="${DATABASE_URL#sqlite:///}"
fi
DB_PATH="$(realpath -m "$DB_PATH")"
if [[ "$DB_PATH" == "$ROOT/expenses.db" ]]; then
  refuse "Refusing to use the repository expenses.db. Choose an isolated SQLite path."
fi

PORT="${PORT:-5000}"
if ! [[ "$PORT" =~ ^[0-9]+$ ]] || (( PORT < 1 || PORT > 65535 )); then
  refuse "PORT must be a number between 1 and 65535."
fi
HOST="127.0.0.1"

# ---- Dependency check ------------------------------------------------------
if [[ ! -x "$VENV_PYTHON" ]]; then
  refuse "Missing virtualenv at $VENV_PYTHON. Create it and install requirements.txt first."
fi
if ! "$VENV_PYTHON" - <<'PY' >/dev/null 2>&1
import flask, flask_sqlalchemy, flask_migrate, flask_login, flask_wtf, dotenv, sqlalchemy
PY
then
  refuse "Python dependencies are incomplete. Run: .venv/bin/pip install -r requirements.txt"
fi

mkdir -p "$STATE_DIR" "$(dirname "$DB_PATH")"

is_project_process() {
  local pid="$1"
  [[ -n "$pid" && -r "/proc/$pid/cmdline" ]] || return 1
  local cmd cwd
  cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
  [[ "$cmd" == *"$ROOT/wsgi.py"* || ( "$cwd" == "$ROOT" && "$cmd" == *"wsgi.py"* ) ]]
}

# ---- Already running -------------------------------------------------------
if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ "$OLD_PID" =~ ^[0-9]+$ ]] && kill -0 "$OLD_PID" 2>/dev/null; then
    if is_project_process "$OLD_PID"; then
      echo "Cloud Expense Tracker is already running (PID $OLD_PID)."
      echo "URL: http://$HOST:$PORT"
      exit 0
    fi
    refuse "PID file points to a non-project process ($OLD_PID); refusing to reuse it."
  fi
  rm -f "$PID_FILE" "$META_FILE"
fi

# ---- Port conflict check ---------------------------------------------------
if ! "$VENV_PYTHON" - "$HOST" "$PORT" <<'PY'
import socket, sys
host, port = sys.argv[1], int(sys.argv[2])
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    sock.bind((host, port))
except OSError:
    sys.exit(1)
finally:
    sock.close()
PY
then
  refuse "Port $PORT on $HOST is already in use. Stop the other process or set PORT."
fi

# ---- Safe local environment ------------------------------------------------
export APP_ENV="development"
unset RENDER RENDER_SERVICE_ID RENDER_EXTERNAL_URL || true
export FLASK_DEBUG="false"
export PORT
export DATABASE_URL
export DB_AUTO_CREATE="false"
export SEED_DEMO_DATA="false"
export SECRET_KEY="${LOCAL_SECRET_KEY:-local-dev-only-cloud-expense-tracker-secret-key-0123456789}"
export AI_ENABLED="${AI_ENABLED:-true}"
export AI_PROVIDER="${AI_PROVIDER:-ollama}"
export AI_MODEL="${AI_MODEL:-qwen3:4b}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
export AI_TIMEOUT_SECONDS="${AI_TIMEOUT_SECONDS:-120}"
export AI_THINK="${AI_THINK:-false}"
export AI_MAX_CONCURRENCY="${AI_MAX_CONCURRENCY:-1}"
# Cloud AI is always disabled in local development.
export AI_CLOUD_ENABLED="false"
export AI_CLOUD_FALLBACK="false"
export AI_CLOUD_OPT_IN="false"
unset AI_CLOUD_API_KEY AI_CLOUD_BASE_URL AI_CLOUD_MODEL || true

# ---- Migrations (reversible, preserves data) ------------------------------
echo "Applying database migrations to isolated SQLite: $DB_PATH"
if ! (cd "$ROOT" && FLASK_APP="wsgi:app" "$VENV_FLASK" db upgrade); then
  refuse "Database migration failed; data was not modified by the launcher."
fi

# ---- Local Ollama check (non-fatal) ---------------------------------------
OLLAMA_STATE="offline"
if "$VENV_PYTHON" - "$OLLAMA_BASE_URL" <<'PY' >/dev/null 2>&1
import json, sys, urllib.request
url = sys.argv[1].rstrip("/") + "/api/tags"
with urllib.request.urlopen(url, timeout=2) as resp:
    data = json.loads(resp.read().decode("utf-8"))
assert isinstance(data.get("models"), list)
PY
then
  OLLAMA_STATE="reachable"
  echo "Local Ollama is reachable at $OLLAMA_BASE_URL (model: $AI_MODEL)."
else
  echo "Warning: local Ollama is not reachable at $OLLAMA_BASE_URL. ASTRA will run with offline rules active."
fi

# ---- Start app -------------------------------------------------------------
echo "Starting Cloud Expense Tracker on http://$HOST:$PORT"
(
  cd "$ROOT"
  nohup setsid "$VENV_PYTHON" "$ROOT/wsgi.py" >"$LOG_FILE" 2>&1 < /dev/null &
  echo $! > "$PID_FILE"
)
APP_PID="$(cat "$PID_FILE")"

READY="false"
for _ in $(seq 1 40); do
  if ! kill -0 "$APP_PID" 2>/dev/null; then
    break
  fi
  if "$VENV_PYTHON" - "http://$HOST:$PORT/healthz" <<'PY' >/dev/null 2>&1
import sys, urllib.request
with urllib.request.urlopen(sys.argv[1], timeout=1) as resp:
    assert resp.status == 200
PY
  then
    READY="true"
    break
  fi
  sleep 0.25
done

if [[ "$READY" != "true" ]] || ! is_project_process "$APP_PID"; then
  echo "Startup failed. Recent log output:" >&2
  tail -n 40 "$LOG_FILE" >&2 || true
  if kill -0 "$APP_PID" 2>/dev/null && is_project_process "$APP_PID"; then
    kill "$APP_PID" 2>/dev/null || true
  fi
  rm -f "$PID_FILE" "$META_FILE"
  exit 1
fi

cat > "$META_FILE" <<EOF
PID=$APP_PID
URL=http://$HOST:$PORT
HOST=$HOST
PORT=$PORT
DATABASE_URL=$DATABASE_URL
DB_PATH=$DB_PATH
LOG_FILE=$LOG_FILE
OLLAMA=$OLLAMA_STATE
APP_ENV=development
CLOUD_AI=disabled
EOF

echo "Started successfully (PID $APP_PID)."
echo "URL: http://$HOST:$PORT"
echo "Log: $LOG_FILE"
echo "Isolated SQLite: $DB_PATH"
echo "Cloud AI: disabled"
echo "Ollama: $OLLAMA_STATE"
