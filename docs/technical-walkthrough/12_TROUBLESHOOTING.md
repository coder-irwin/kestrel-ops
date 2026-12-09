# 12 — Troubleshooting Guide

Diagnosed directly from observed codebase behaviors and live testing.

---

## Issue 1: `POST /api/proxy/probe` Returns `HTTP 502` with `HTTP 407 Proxy Authentication Required`
- **Cause**: Either DataImpulse traffic quota is exhausted, credentials in `.env` are incorrect, or an explicit override URL omitted `user:pass`.
- **Resolution**:
  1. Confirm `INSTAGRAM_PROXY` / `PROXY_USER` + `PROXY_PASS` in `.env`.
  2. Check DataImpulse dashboard remaining residential GB balance.
  3. Re-test via **Probe DataImpulse** in the UI or `curl -s -X POST http://127.0.0.1:5080/api/proxy/probe -d '{}'`.

## Issue 2: `POST /api/proxy/probe` Returns `"Only DataImpulse gateways (*.dataimpulse.com) are supported"`
- **Cause**: Attempted to configure a third-party/unsupported proxy host in `unified_suite`.
- **Resolution**: Supply a valid `gw.dataimpulse.com:823` gateway URL per architecture constraints.

## Issue 3: Port `5080` (or `5050` / `5055`) Already in Use
- **Check active listener**:
  ```bash
  lsof -iTCP:5080 -sTCP:LISTEN -n -P
  ```
- **Resolution**: Stop stale PID cleanly or run on an alternate port: `UNIFIED_PORT=5085 .venv/bin/python unified_suite/app.py`.

## Issue 4: `Playwright Chromium` Missing or Browser Launch Fails
- **Cause**: Browser binaries not installed inside `.venv`, or stale browser lock in profile dir.
- **Resolution**:
  ```bash
  .venv/bin/python -m playwright install chromium
  ```
  Then click **Clear Profiles & Reset Telemetry** in the **Instagram Suite** tab.

## Issue 5: YouTube Worker Stops Early (`YouTube anti-bot verification challenge appeared`)
- **Cause**: YouTube triggered a live verification prompt (`view_worker.py`). By design, Kestrel Ops halts cleanly without attempting to bypass challenges.
- **Resolution**: Lower `CONCURRENCY`, verify DataImpulse exit IP health, and use realistic watch/interval spreads.

## Issue 6: `Safety Gate` Shows `STOP` (`Score < 50`)
- **Cause**: Proxy failed verification while `INSTAGRAM_PROXY_REQUIRED=true`, HTTP `429` challenge recorded, or repeated crashes incremented `consecutive_crashes` in `ig_ops_suite/data/instagram_state.json`.
- **Resolution**: Resolve proxy connectivity first, then click **Re-Assess Safety Gate** (or **Clear Profiles & Reset Telemetry**).
