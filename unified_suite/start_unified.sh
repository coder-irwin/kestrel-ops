#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "======================================================================"
echo "  Kestrel Ops - Setup and Launch"
echo "======================================================================"

find_python() {
  for cand in python3.14 python3.13 python3.12 python3.11 python3.10 python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
      if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
        command -v "$cand"
        return 0
      fi
    fi
  done
  return 1
}

if [ ! -x "$ROOT_DIR/.venv/bin/python" ]; then
  SYS_PY="$(find_python || true)"
  if [ -z "$SYS_PY" ]; then
    echo "[ERROR] Python 3.10 or newer is required. Install it from https://www.python.org/downloads/ and retry."
    exit 1
  fi
  echo "[1/4] Creating virtual environment at .venv using $SYS_PY ..."
  "$SYS_PY" -m venv "$ROOT_DIR/.venv"
else
  echo "[1/4] Using existing virtual environment (.venv)."
fi

PY="$ROOT_DIR/.venv/bin/python"

if ! "$PY" -c "import flask, playwright, pandas, openpyxl, requests, dotenv" >/dev/null 2>&1; then
  echo "[2/4] Installing Python dependencies from requirements.txt ..."
  "$PY" -m pip install --upgrade pip --quiet
  "$PY" -m pip install -r "$ROOT_DIR/requirements.txt"
else
  echo "[2/4] Python dependencies already installed."
fi

if ! "$PY" -c "from pathlib import Path; from playwright.sync_api import sync_playwright; pw = sync_playwright().start(); exe = Path(pw.chromium.executable_path); pw.stop(); raise SystemExit(0 if exe.exists() else 1)" >/dev/null 2>&1; then
  echo "[3/4] Installing Playwright Chromium browser runtime ..."
  "$PY" -m playwright install chromium
else
  echo "[3/4] Playwright Chromium runtime already installed."
fi

if [ ! -f "$ROOT_DIR/.env" ] && [ -f "$ROOT_DIR/.env.example" ]; then
  cp "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
  echo "[4/4] Created .env from .env.example."
  echo "      IMPORTANT: Edit .env and set PROXY_USER / PROXY_PASS for DataImpulse before running live probes."
else
  echo "[4/4] Configuration file (.env) detected."
fi

PORT="${UNIFIED_PORT:-5080}"
HOST="${UNIFIED_HOST:-127.0.0.1}"
URL="http://${HOST}:${PORT}"

echo "Starting Kestrel Ops Control Plane on ${URL} ..."
if [ "${KESTREL_NO_BROWSER:-0}" != "1" ]; then
  (
    sleep 2
    if command -v open >/dev/null 2>&1; then
      open "$URL" >/dev/null 2>&1 || true
    elif command -v xdg-open >/dev/null 2>&1; then
      xdg-open "$URL" >/dev/null 2>&1 || true
    fi
  ) &
fi

exec "$PY" "$ROOT_DIR/unified_suite/app.py"
