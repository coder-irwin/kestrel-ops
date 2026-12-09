# TikTok Manual Account & Diagnostic Controller (`poc_script_tiktok`)

A human-assisted TikTok browser controller and real-time diagnostic dashboard powered by [`tiktok_shared`](../tiktok_shared/), using **DataImpulse** as the sole supported residential proxy provider.

## Features
- **1-Click Launchers**: Double-clickable `START_HERE_WINDOWS.bat` and `START_HERE_MAC.command`.
- **DataImpulse-Only Proxy & Diagnostics**: Pre-flight DNS, authentication, latency, ASN reputation checks, and sticky residential sessions (`;sessid.<id>`).
- **Supported Browser Runtimes**: Supports Official Google Chrome and Playwright Chromium (`chrome` / `chromium`) using documented Playwright launch options only (no WebDriver concealment or fingerprint spoofing).
- **Local Dashboard & Phase 4 Observer**: Companion web UI on port `4950` with `/api/metrics` and `/api/diagnostics` real-time passive browser/DOM/network telemetry and sanitized storage (`data/tiktok_accounts_record.json`).

## Directory Structure
```
poc_script_tiktok/
├── START_HERE_WINDOWS.bat     # 1-Click launcher for Windows
├── START_HERE_MAC.command     # 1-Click launcher for macOS
├── run_mac_linux.sh           # Shell runner for macOS & Linux
├── run_windows.bat            # Batch runner for Windows
├── app.py                     # Controller, web dashboard & diagnostic observer
├── stealth_engine.py          # Deprecated no-op shim (stealth overrides disabled)
├── json_manager.py            # Sanitized JSON storage & Schema 2.0.0 validator
├── requirements.txt           # Python dependencies (playwright==1.64.1)
├── HOW_TO_USE.txt             # Step-by-step operator guide
├── data/
│   └── tiktok_accounts_record.json  # Sanitized auto-generated records
└── tests/
    └── test_tiktok_tool.py    # Automated test suite
```
