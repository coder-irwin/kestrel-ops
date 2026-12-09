# 08 — Configuration Guide

## How Configuration Resolves Across Suites

`_load_workspace_env()` inside `unified_suite/orchestrator.py:21-38` loads `.env` files in strict precedence order using `os.environ.setdefault()`:

1. Explicit OS / shell environment variables (`os.environ`) — **highest priority**
2. Root `.env` (`.env`)
3. `ig_ops_suite/.env`
4. `yt_watch_engine/.env`

---

## Configuring Each Subsystem

### 1. DataImpulse Proxy Setup (All Three Platforms)
You may configure DataImpulse in **either** style:
- **Split credentials**:
  ```ini
  PROXY_SERVER=http://gw.dataimpulse.com:823
  PROXY_USER=your_username
  PROXY_PASS=your_password
  PROXY_COUNTRY=us
  ```
- **Embedded URL**:
  ```ini
  INSTAGRAM_PROXY=http://your_username__cr.us:your_password@gw.dataimpulse.com:823
  ```
`SuiteCoordinator.probe_proxy()` automatically prefers authenticated URLs first and falls back to injecting `PROXY_USER`/`PROXY_PASS` into `PROXY_SERVER` so `HTTP 407` never occurs from bare host strings.

### 2. Browser Engine & Timeouts (`tiktok_shared` & `ig_ops_suite`)
- `INSTAGRAM_BROWSER_PROFILE` sets persistent profile storage root (`ig_ops_suite/data/browser_profile/<engine>`).
- `TIKTOK_BROWSER_ENGINE=chrome|chromium` selects Official Chrome vs Playwright Chromium.
- `BROWSER_STARTUP_TIMEOUT_MS=20000`, `BROWSER_NAVIGATION_TIMEOUT_MS=30000`, `RATE_LIMIT_CIRCUIT_THRESHOLD=5`, `RATE_LIMIT_CIRCUIT_RESET_SEC=30.0`.

### 3. YouTube Bandwidth & Worker Defaults
- Configure `TARGET_URL`, `TARGET_VIEWS`, `CONCURRENCY` (clamped `1–20`), `MIN_WATCH_SECONDS` (`>= 30`), `PLAYBACK_RATE`, and `FORCE_144P=true`.

### 4. Security Hygiene Rules
- Never place real `.env` secrets inside Git, screenshots, JSON payloads, or markdown docs.
- Never put plaintext credentials into `proxies.txt` if sharing the workspace; rely on `.env` instead.
