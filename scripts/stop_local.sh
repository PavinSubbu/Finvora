#!/usr/bin/env bash
# Safely stop only the Cloud Expense Tracker instance started by start_local.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE_DIR="${ASTRA_STATE_DIR:-/tmp/opencode}"
PID_FILE="${ASTRA_PID_FILE:-$STATE_DIR/cloud-expense-local.pid}"
META_FILE="${ASTRA_META_FILE:-$STATE_DIR/cloud-expense-local.meta}"

if [[ ! -f "$PID_FILE" ]]; then
  echo "No PID file found; Cloud Expense Tracker does not appear to be running."
  rm -f "$META_FILE"
  exit 0
fi

PID="$(cat "$PID_FILE" 2>/dev/null || true)"
if ! [[ "$PID" =~ ^[0-9]+$ ]]; then
  echo "Invalid PID file; cleaning up."
  rm -f "$PID_FILE" "$META_FILE"
  exit 1
fi

if ! kill -0 "$PID" 2>/dev/null; then
  echo "Process $PID is not running; removing stale PID file."
  rm -f "$PID_FILE" "$META_FILE"
  exit 0
fi

is_project_process() {
  local pid="$1"
  [[ -r "/proc/$pid/cmdline" ]] || return 1
  local cmd cwd
  cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
  [[ "$cmd" == *"$ROOT/wsgi.py"* || ( "$cwd" == "$ROOT" && "$cmd" == *"wsgi.py"* ) ]]
}

if ! is_project_process "$PID"; then
  echo "REFUSED: PID $PID does not belong to this project ($ROOT/wsgi.py). Removing stale PID file only." >&2
  rm -f "$PID_FILE" "$META_FILE"
  exit 2
fi

echo "Stopping Cloud Expense Tracker (PID $PID)..."
kill -TERM "$PID" 2>/dev/null || true
for _ in $(seq 1 40); do
  if ! kill -0 "$PID" 2>/dev/null; then
    break
  fi
  sleep 0.25
done

if kill -0 "$PID" 2>/dev/null; then
  if is_project_process "$PID"; then
    echo "Process did not stop in time; sending SIGKILL."
    kill -KILL "$PID" 2>/dev/null || true
  else
    echo "PID $PID changed owner/process; refusing to kill." >&2
    rm -f "$PID_FILE" "$META_FILE"
    exit 2
  fi
fi

rm -f "$PID_FILE" "$META_FILE"
echo "Stopped. Database data was preserved."
