#!/usr/bin/env bash
cd "$(dirname "$0")"

if command -v python3 &>/dev/null; then
    PY="python3"
else
    PY="python"
fi

if [ ! -d ".venv" ]; then
    $PY -m venv .venv
fi

source .venv/bin/activate
pip install -r requirements.txt --quiet
python app.py "$@"
