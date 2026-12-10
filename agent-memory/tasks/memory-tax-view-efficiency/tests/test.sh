#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TASK_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ -f "/app/history.sqlite" ] && [ -z "${APP_DIR:-}" ]; then
  APP_DIR="/app"
  TESTS_DIR="/tests"
  LOGS_DIR="/logs"
else
  APP_DIR="${APP_DIR:-$TASK_DIR/.workspace/app}"
  TESTS_DIR="${TESTS_DIR:-$SCRIPT_DIR}"
  LOGS_DIR="${LOGS_DIR:-$TASK_DIR/.workspace/logs}"
fi

rm -f "/logs/verifier/reward.json" 2>/dev/null || true
rm -f "$LOGS_DIR/verifier/reward.json" 2>/dev/null || true

if [ ! -f "$TESTS_DIR/data.sha256" ] || [ ! -f "$TESTS_DIR/evaluate.py" ]; then
  echo "Verifier fixture missing in $TESTS_DIR" >&2
  exit 2
fi

if python3 -c "import sys" >/dev/null 2>&1; then
  PY_BIN="python3"
elif [ -x "/c/Users/Chasen/AppData/Local/Python/pythoncore-3.14-64/python.exe" ]; then
  PY_BIN="/c/Users/Chasen/AppData/Local/Python/pythoncore-3.14-64/python.exe"
else
  PY_BIN="python"
fi

mkdir -p "$LOGS_DIR/verifier"

if [ "$APP_DIR" = "/app" ]; then
  if ! sha256sum --check --quiet "$TESTS_DIR/data.sha256" 2>/dev/null; then
    printf '{"reward": 0}\n' > "$LOGS_DIR/verifier/reward.json"
    exit 0
  fi
else
  if ! sed "s|  /app/|  $APP_DIR/|g" "$TESTS_DIR/data.sha256" | sha256sum --check --quiet 2>/dev/null; then
    printf '{"reward": 0}\n' > "$LOGS_DIR/verifier/reward.json"
    exit 0
  fi
fi

"$PY_BIN" "$TESTS_DIR/evaluate.py" --app-dir "$APP_DIR" --logs-dir "$LOGS_DIR" --tests-dir "$TESTS_DIR"
