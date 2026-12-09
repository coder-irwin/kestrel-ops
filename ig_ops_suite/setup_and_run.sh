#!/usr/bin/env bash
# ==============================================================================
# Kestrel Instagram Suite - Autonomous End-to-End Setup & Runner
# Supports macOS and all standard Linux distributions (Ubuntu, Debian, Fedora, Arch)
# ==============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=================================================================="
echo "    KESTREL INSTAGRAM SUITE - 1-CLICK INSTALLER & LAUNCHER"
echo "=================================================================="
echo "Working directory: $SCRIPT_DIR"

OS_TYPE="$(uname -s)"
echo "[+] Detected Platform: $OS_TYPE"

# Run full unified installer if .venv is not set up yet
if [ ! -x "$SCRIPT_DIR/.venv/bin/python" ]; then
    echo "[*] Running initial installation..."
    bash "$SCRIPT_DIR/install-instagram.sh"
fi

# Start persistent background service (server.py)
"$SCRIPT_DIR/instagram" start

URL="http://127.0.0.1:5050"
echo "=================================================================="
echo "[+] Dashboard ready at $URL"
echo "=================================================================="

if [ "$OS_TYPE" = "Darwin" ]; then
    open "$URL" 2>/dev/null || true
elif [ "$OS_TYPE" = "Linux" ]; then
    xdg-open "$URL" 2>/dev/null || true
fi
