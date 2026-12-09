# 04 — Complete Tool & Integration Guide

Every internal tool, HTTP endpoint, Python SDK/library, and external service integration used across the project is documented below with source references and verified commands.

---

## 1. Framework & SDK Integrations

| Tool / Library | Installed Version | Required? | Purpose & Where Used |
|---|---|---|---|
| **Python** | `3.14.5` (supports `3.11+`) | Required | Core runtime across all modules and asyncio loops |
| **Flask & Werkzeug** | `Flask==3.1.3`, `Werkzeug==3.1.9` | Required | Web UI, REST endpoints, and SSE streaming in `unified_suite/app.py`, `yt_watch_engine/app.py`, `ig_ops_suite/server.py` |
| **Playwright** | `1.64.1` (workspace `.venv`) | Required | Headed/headless browser orchestration (Chromium, Google Chrome, Edge, Brave, Firefox) |
| **python-dotenv** | `1.2.4` | Required | Loads `.env` configurations without hardcoding secrets |
| **requests** | `2.34.2` | Required | HTTP client used by external API integrations |
| **pandas & openpyxl** | `pandas==3.1.1`, `openpyxl==3.1.5` | Optional (IG Excel batch) | Reads `accounts_template.xlsx` for Instagram batch registration |

---

## 2. Internal Application Tools (`unified_suite/`)

### Tool A: DataImpulse Proxy Probe (`validate_dataimpulse_proxy`)
- **What & Why**: Validates residential proxy credentials, appends country/sticky `sessid`, enforces DataImpulse-only hostnames (`*.dataimpulse.com`), and confirms live outbound exit IP & latency before running browser workflows.
- **Implemented In**: `unified_suite/proxy_bridge.py:86-173`, invoked by `SuiteCoordinator.probe_proxy()` (`unified_suite/orchestrator.py:139-174`) and `POST /api/proxy/probe`.
- **Dependencies**: Python stdlib `urllib.request`, `urllib.parse`, `base64`, `secrets`, plus outbound access to `http://api.ipify.org?format=json` via `gw.dataimpulse.com:823`.
- **Input Parameters**: `proxy_url: str`, `country: str = "us"`, `timeout_sec: float = 8.0`.
- **Verified Output (HTTP `200 OK`)**:
  ```json
  {
    "connected": true,
    "exit_ip": "95.135.204.126",
    "latency_ms": 707.7,
    "message": "DataImpulse verified. Exit IP 95.135.204.126 (707.7ms)",
    "provider": "DataImpulse",
    "proxy_masked": "http://gw.dataimpulse.com:823",
    "status": "online",
    "sticky_session_id": "04e250de"
  }
  ```
- **Independent Test Command**:
  ```bash
  curl -s -X POST http://127.0.0.1:5080/api/proxy/probe -H "Content-Type: application/json" -d '{}'
  ```
- **Errors & Customization**: Returns `400` if unconfigured, `502` on non-DataImpulse hosts (`provider: "Unsupported"`), timeout, or `HTTP 407 Proxy Authentication Required`. Change target IP echo host on `proxy_bridge.py:132`.

### Tool B: Secret & PII Redaction Helpers (`redact_proxy_url`, `mask_contact`, `sanitize_account_record`)
- **What & Why**: Guarantees zero leakage of passwords, email passwords, OTPs, cookies, or unmasked PII across `/api/accounts` and SSE logs.
- **Implemented In**: `unified_suite/proxy_bridge.py:21-83`.
- **Test Independently**: `.venv/bin/python -m unittest unified_suite.tests.test_unified_suite.TestProxyBridgeAndRedaction -v`.

### Tool C: Unified SSE Event Publisher (`SuiteCoordinator.publish_event`)
- **What & Why**: Pushes real-time structured events (`timestamp`, `platform`, `level`, `title`, `message`, `data`) from any background worker or adapter to connected browsers.
- **Implemented In**: `unified_suite/orchestrator.py:55-76`, streamed via `GET /api/events` (`unified_suite/app.py:73-84`).

---

## 3. Integrated External Services & CLI Tools

### External Service 1: DataImpulse Residential Gateway *(Required for proxied runs; optional for offline tests)*
- **Role**: Provides country-targeted sticky residential IPs via `gw.dataimpulse.com:823`.
- **Config Keys**: `PROXY_SERVER`, `PROXY_USER`, `PROXY_PASS`, `PROXY_COUNTRY` (or full `INSTAGRAM_PROXY` / `PROXY_GATEWAY` URL).

### External Service 2: MXroute IMAP Reader (`ig_ops_suite/mxroute_client.py`) *(Optional — for Email OTP flows)*
- **What & Why**: Connects over SSL (`imaplib.IMAP4_SSL`, default `tuesday.mxrouting.net:993`) to count messages or retrieve verification OTP codes during email signup.
- **Exposed Endpoint**: `POST /api/instagram/test-mailbox` (`{"email": "...", "password": "...", "server": "...", "port": 993}`).
- **Errors**: Invalid mailbox credentials return `400` (`IMAP connection failed: ...`). Credentials are never written to disk by `test-mailbox`.

### External Service 3: SMSPool Client (`ig_ops_suite/smspool_client.py`) *(Optional — for SMS OTP flows)*
- **What & Why**: Wraps SMSPool REST endpoints (`SMSPOOL_API_KEY`) for virtual number provisioning and OTP retrieval with `rate_limiter` backoff on HTTP `503`.
- **Verified Behavior**: Unit-tested with mock local HTTP server inside `ig_ops_suite/tests/test_rate_limiter_and_telemetry.py` (`SMSPool HTTP error 503` recovery confirmed).

### Internal Service 4: Playwright Multi-Browser Controller (`ig_ops_suite/core/browser_manager.py`)
- **What & Why**: Probes installed browsers (`chromium`, `chrome`, `msedge`, `brave`, `firefox`, `webkit`) and launches isolated headed windows with DataImpulse proxy arguments and optional redacted HAR capture (`capture_har=true`).
- **Exposed Endpoints**:
  - `POST /api/browser/open` (`{"platform": "instagram_signup|tiktok_signup|ip_check", "browser": "chromium|chrome", "capture_har": false}`)
  - `POST /api/browser/close`
  - `POST /api/browser/clear`

### Internal Service 5: Centralized Error Classifier (`tiktok_shared/error_classifier.py`)
- **What & Why**: Categorizes browser, network, proxy, and platform failures across 15 deterministic categories (`CLIENT_VALIDATION`, `BROWSER_INITIALIZATION`, `BROWSER_DISCONNECTED`, `NAVIGATION_TIMEOUT`, `DNS_FAILURE`, `PROXY_AUTH_FAILURE`, `PROXY_CONNECTION_FAILURE`, `HTTP_RATE_LIMIT`, `HTTP_FORBIDDEN`, `PLATFORM_ATTEMPT_LIMIT`, `PLATFORM_APPLICATION_ERROR`, `VERIFICATION_REQUIRED`, `CAPTCHA_REQUIRED`, `UNKNOWN_PLATFORM_ERROR`, `AUXILIARY_FAILURE`).
- **Exposed Endpoint**: `GET /api/tiktok/taxonomy` (`schema_version: 2.0.0`).

### CLI Utility 6: Instagram Service CLI (`ig_ops_suite/instagram` -> `cli.py`) *(Optional standalone management)*
- **Commands**: `./instagram start`, `./instagram stop`, `./instagram restart`, `./instagram status`, `./instagram logs`, `./instagram doctor`.
