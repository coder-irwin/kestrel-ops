#!/usr/bin/env bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_EXEC="$(command -v python3 || command -v python)"
if [ -z "$PYTHON_EXEC" ]; then
    echo "[ERROR] Python 3 is required to bootstrap the Instagram Suite installer." >&2
    exit 1
fi
exec "$PYTHON_EXEC" "$SCRIPT_DIR/installer.py" "$@"
