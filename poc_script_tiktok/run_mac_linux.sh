#!/usr/bin/env bash
# macOS & Linux Universal Runner
cd "$(dirname "$0")"

echo "Starting TikTok Manual Controller (DataImpulse Only) on Unix/macOS..."

if command -v python3 &>/dev/null; then
    PY="python3"
else
    PY="python"
fi

if [ ! -d ".venv" ]; then
    $PY -m venv .venv
fi

source .venv/bin/activate

if ! python -c "import playwright" &>/dev/null; then
    pip install -r requirements.txt
    python -m playwright install chromium
fi

python app.py
