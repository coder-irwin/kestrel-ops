# Complete Tool & API Reference

Kestrel Ops Control Plane exposes **13 HTTP/SSE endpoints** inside `unified_suite/app.py`, backed by **4 security/proxy utilities** (`unified_suite/proxy_bridge.py`) and **3 platform adapters** bridging the underlying standalone modules.

---

## Part 1: Proxy & Sanitization Utilities (`unified_suite/proxy_bridge.py`)

### 1. `validate_dataimpulse_proxy(proxy_url, country="us", timeout_sec=8.0)`
- **Purpose**: Validates residential proxy syntax, enforces DataImpulse-only host policy, attaches sticky `sessid`, and checks live egress IP/latency.
- **Inputs**: `proxy_url: str`, `country: str`, `timeout_sec: float`.
- **Output**: `{"connected": bool, "provider": "DataImpulse"|"Unsupported", "status": "online"|"error"|"unconfigured", "exit_ip": str, "sticky_session_id": str, "latency_ms": float, "proxy_masked": str, "message": str}`.
- **Error Handling**: Returns structured `407` quota guidance on `HTTP 407`, or timeout/connection message without crashing callers.

### 2. `redact_proxy_url(proxy_url)`, `mask_contact(value)`, `sanitize_account_record(rec, platform)`
- **Purpose**: Defense-in-depth scrubbing layer preventing credentials, plaintext emails/phones, passwords, OTPs, and cookies from leaving API routes.
- **Verified Output Example**:
  - Input: `{"email": "bob@example.com", "password": "PlaintextPassword!", "otp": "123456", "username": "bob_test"}`
  - Output: `{"platform": "Instagram", "username": "bob_test", "contact_masked": "bo***b@example.com", ...}` (zero secret keys present).

---

## Part 2: Unified REST & SSE API Endpoints (`unified_suite/app.py`)

### 1. `GET /`
- **Purpose**: Serves the 4-tab unified dashboard HTML.
- **Status**: `200 OK` HTML.

### 2. `GET /health`
- **Purpose**: Cross-platform health summary checking Safety Gate tier, browser runtime availability, and subsystem status.
- **Verified Output**:
  ```json
  {
    "healthy": true,
    "platforms": {
      "instagram": {"healthy": true, "safety_tier": "LOW_RISK"},
      "tiktok": {"healthy": true, "schema_version": "2.0.0"},
      "youtube": {"healthy": true, "running": false}
    },
    "service": {"name": "Kestrel Ops Control Plane", "version": "1.0.0"}
  }
  ```

### 3. `GET /api/overview?refresh=false|true`
- **Purpose**: Single JSON snapshot combining YouTube, Instagram, TikTok states, and `registry_totals`.
- **Error Handling**: Uses cached proxy check unless `refresh=true` is passed to avoid UI blocking.

### 4. `GET /api/events`
- **Purpose**: Real-time Server-Sent Events (`text/event-stream`) streaming events from YouTube workers, Safety Gate evaluations, IMAP checks, browser launches, and proxy probes.

### 5. `POST /api/proxy/probe`
- **Inputs**: `{"proxy": "optional DataImpulse URL", "country": "us"}` (falls back to `.env` defaults if omitted).
- **Responses**: `200` connected, `400` unconfigured, `502` connection/auth error.

### 6. `POST /api/browser/open`, `POST /api/browser/close`, `POST /api/browser/clear`
- **Purpose**: Launches manual visible Playwright `chrome` or `chromium` browser through isolated profile + DataImpulse proxy (`instagram_signup`, `tiktok_signup`, `ip_check`, with optional `capture_har`), closes active browser, or clears profiles & stale error counters.

### 7. `GET /api/accounts?platform=all|youtube|instagram|tiktok`
- **Purpose**: Returns up to 100 latest sanitized execution/account rows across all three platforms sorted newest first.
- **Security**: Strictly sanitized via `sanitize_account_record()` and `redact_proxy_url()`.

### 8. `GET /api/youtube/status`, `POST /api/youtube/campaign/start`, `POST /api/youtube/campaign/stop`
- **Purpose**: Reports `yt_watch_engine` metrics (`1,000` attempts, `94.9%` success, `5,780.55 MB` saved) and starts/stops campaigns either via live delegation to `:5055` or in-process `asyncio.gather` workers.

### 9. `GET /api/instagram/status`, `POST /api/instagram/safety-check`, `POST /api/instagram/test-mailbox`
- **Purpose**: Surfaces Instagram Safety Gate score/factors, triggers live proxy re-assessment, and verifies MXroute IMAP (`server:993`) without persisting credentials.

### 10. `GET /api/tiktok/status`, `GET /api/tiktok/taxonomy`
- **Purpose**: Returns `tiktok_shared` configuration, circuit breaker & cooldown state, redacted `/passport/` HAR counts, and the 15-category `ERROR_TAXONOMY` (`schema_version: 2.0.0`).
