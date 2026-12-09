#!/usr/bin/env bash
# macOS 1-Click Double-Clickable Launcher
cd "$(dirname "$0")"

echo "======================================================================"
echo "  TIKTOK VERIFICATION RUNNER (DATAIMPULSE RESIDENTIAL PROXY)"
echo "  1-Click Runner for macOS"
echo "======================================================================"
echo ""

if command -v python3 &>/dev/null; then
    PY_CMD="python3"
elif command -v python &>/dev/null; then
    PY_CMD="python"
else
    echo "[ERROR] Python 3 was not found. Please install Python 3.10+ from python.org."
    exit 1
fi

if [ ! -d ".venv" ]; then
    echo "[*] Creating isolated virtual environment..."
    $PY_CMD -m venv .venv
fi

source .venv/bin/activate

if ! python -c "import playwright" &>/dev/null; then
    echo "[*] Installing dependencies (Playwright)..."
    pip install -r requirements.txt --quiet
    python -m playwright install chromium
fi

python app.py
