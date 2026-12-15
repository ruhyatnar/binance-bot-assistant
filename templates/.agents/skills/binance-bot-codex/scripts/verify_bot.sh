#!/usr/bin/env bash
set -euo pipefail

# Safe verification runner for binance-bot.py
# Usage: verify_bot.sh [--fast] [pytest args...]
# Set BOT_REPO_ROOT to the target repository when it is not the current directory.

REPO_ROOT="${BOT_REPO_ROOT:-$PWD}"
REPO_ROOT="$(cd "$REPO_ROOT" && pwd)"
cd "$REPO_ROOT"

PYTHON="$REPO_ROOT/venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "ERROR: $PYTHON not found or not executable. Run ./install.sh or create venv first." >&2
  exit 2
fi

FAST_ONLY=false
PYTEST_ARGS=()
for arg in "$@"; do
  if [[ "$arg" == "--fast" ]]; then
    FAST_ONLY=true
  else
    PYTEST_ARGS+=("$arg")
  fi
done

echo "[1/5] Byte-compile check..."
"$PYTHON" -m compileall -q config core scripts server strategy tests main.py

echo "[2/5] Environment template drift check..."
"$PYTHON" scripts/check_env_drift.py

echo "[3/5] Local read-only doctor (--skip-rest --skip-port)..."
"$PYTHON" main.py doctor --skip-rest --skip-port

if command -v node >/dev/null 2>&1 && [[ -f "$REPO_ROOT/package.json" ]]; then
  echo "[4/5] WebUI JS syntax check..."
  npm run --silent check:js
else
  echo "[4/5] Skipping WebUI JS syntax check (node or package.json unavailable)."
fi

if [[ "$FAST_ONLY" == "true" ]]; then
  echo "[5/5] Fast checks complete; pytest skipped."
  exit 0
fi

if [[ ${#PYTEST_ARGS[@]} -eq 0 ]]; then
  PYTEST_ARGS=(-q)
fi

echo "[5/5] Pytest: ${PYTEST_ARGS[*]}"
"$PYTHON" -m pytest "${PYTEST_ARGS[@]}"
