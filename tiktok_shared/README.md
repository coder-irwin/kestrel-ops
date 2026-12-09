# `tiktok_shared` — Shared TikTok Reliability, Diagnostics & Rate-Limit Core

Centralized Python core package shared across:
- `tiktok_phone_webshare` (CLI & scripted phone/email verification runner)
- `poc_script_tiktok` (Local dashboard & supported manual browser launcher)
- `ig_ops_suite` (TikTok preset diagnostic telemetry integration)

---

## Architecture
- `config.py` — Loads environment variables safely without polluting `urllib` global proxy handlers.
- `browser_manager.py` — Unified Chrome + Playwright Chromium manager using supported launch configs only (no stealth/WebDriver/fingerprint spoofing).
- `proxy_manager.py` — **DataImpulse-only** proxy manager with DNS pre-flight, sticky sessions (`;sessid.<8hex>;sessttl.<ttl>`), latency tracking, TLS/auth/timeout/quota classification, and ASN diagnostics.
- `session_manager.py` — Session lifecycle & TTL expiry tracking.
- `verification_manager.py` — Independent `PhoneVerificationWorkflow` and `EmailVerificationWorkflow` sharing one state machine:
  `IDLE -> VALIDATING -> SUBMISSION_RECORDED -> SUCCESS | REJECTED | RESTRICTED`
- `rate_limiter.py` & `circuit_breaker.py` — HTTP `429` (`Retry-After`), HTTP `403` halt, `503`/`5xx` backoff, duplicate prevention, hashed persistent cooldowns, and circuit breakers.
- `telemetry.py` & `structured_logger.py` — Redacted JSONL + rotating logs and execution metrics.
- `mock_services/` — Offline local HTTP mock servers (`mock_email_verification.py`, `mock_phone_verification.py`).

---

## Environment Variables (`.env.example`)
| Variable | Default | Purpose |
|---|---|---|
| `PROXY_SERVER` | `http://gw.dataimpulse.com:823` | DataImpulse residential gateway URL |
| `PROXY_USER` / `PROXY_PASS` | *(empty)* | DataImpulse account credentials |
| `PROXY_COUNTRY` | `us` | Country routing hint (`__cr.us`) |
| `PROXY_STICKY_TTL_MIN` | `30` | Sticky session duration in minutes (`;sessttl.`) |
| `PROXY_TIMEOUT_SEC` | `8.0` | Probe timeout (seconds) |
| `PROXY_MAX_RETRIES` | `2` | Bounded retries for transient probe errors |
| `TIKTOK_BROWSER_ENGINE` | `chrome` | `chrome` (Official Google Chrome) or `chromium` (Playwright Chromium) |
| `TIKTOK_HEADLESS` | `false` | Headless browser flag |
| `TIKTOK_LOCALE` | `en-US` | Context locale |
| `TIKTOK_TIMEZONE_ID` | *(blank)* | Optional explicit IANA timezone (records actual runtime timezone without spoofing) |
| `TIKTOK_ACCOUNT_QUOTA_PER_HOUR` | `3` | Per-account hourly submission quota |
| `TIKTOK_DEST_QUOTA_PER_HOUR` | `2` | Per-destination hourly submission quota |
| `TIKTOK_ATTEMPT_COOLDOWN_SEC` | `1800` | Cooldown lock after TikTok restriction |

---

## Running Phase 4 Manual Interactive Diagnostic Mode (Observation-Only)
Launches a headed Chrome or Playwright Chromium window on `https://www.tiktok.com/signup` with a live local diagnostic dashboard (`http://127.0.0.1:4960`) without automated form fills, OTP handling, retries, or proxy rotation:
```bash
.venv/bin/python tiktok_shared/manual_dashboard.py --browser chrome
# or via tiktok_phone_webshare:
.venv/bin/python tiktok_phone_webshare/app.py --manual-diagnostic --browser chrome
```

## Running Tests
```bash
.venv/bin/python -m unittest discover -s tests -v
```
