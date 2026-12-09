#!/usr/bin/env bash
# macOS 1-Click Double-Clickable Launcher for TikTok Stealth Tool
cd "$(dirname "$0")"

echo "======================================================================"
echo "  TIKTOK MANUAL CONTROLLER & DIAGNOSTIC UI (DATAIMPULSE ONLY)"
echo "  1-Click Setup for macOS"
echo "======================================================================"
echo ""

# Find Python 3
if command -v python3 &>/dev/null; then
    PY_CMD="python3"
elif command -v python &>/dev/null; then
    PY_CMD="python"
else
    echo "[ERROR] Python 3 was not found. Please install Python 3.10+ from python.org."
    exit 1
fi

# Check / Setup Virtualenv
if [ ! -d ".venv" ]; then
    echo "[*] Initializing isolated virtual environment..."
    $PY_CMD -m venv .venv
fi

source .venv/bin/activate

# Check / Install Playwright
if ! python -c "import playwright" &>/dev/null; then
    echo "[*] Installing required dependencies (Playwright)..."
    pip install --upgrade pip --quiet
    pip install -r requirements.txt --quiet
fi

# Check Chromium binary
if ! python -c "import os, sys; from playwright.sync_api import sync_playwright; p=sync_playwright().start(); ex=p.chromium.executable_path; p.stop(); sys.exit(0 if os.path.exists(ex) else 1)" &>/dev/null; then
    echo "[*] Installing Chromium binary for Playwright (~130MB)..."
    python -m playwright install chromium
fi

echo "[*] Starting TikTok Manual Controller & Diagnostic UI..."
python app.py
