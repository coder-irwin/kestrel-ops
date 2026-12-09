# Validation & Testing Report — Kestrel Ops Unified Suite

This report documents all executed validation checks, bug fixes verified during live testing, and clearly separated scope boundaries across the unified control plane (`unified_suite/`) and integrated subsystems.

---

## 1. Test Suites Executed (Observed Results)

| Suite | Command | Latest Observed Result |
|---|---|---|
| **Syntax Compilation** | `.venv/bin/python -m py_compile unified_suite/*.py unified_suite/adapters/*.py unified_suite/tests/*.py` | Exit `0` |
| **Unified Control Plane Tests** | `.venv/bin/python -m unittest discover -s unified_suite/tests -v` | **`Ran 8 tests in 8.841s — OK`** (0 failures, 0 skipped) |
| **Instagram Suite Reliability Tests** | `.venv/bin/python -m unittest discover -s ig_ops_suite/tests -q` | **`Ran 18 tests in 14.382s — OK`** |
| **TikTok Shared Core Tests** | `.venv/bin/python -m unittest discover -s tiktok_shared/tests -q` | **`Ran 16 tests in 20.783s — OK`** |

---

## 2. Live HTTP & Integration Verification (`http://127.0.0.1:5080`)

Verified live against the running `unified_suite/app.py` process (daemon PID on port `5080`):

- `GET /` -> `200 OK` (`15027 bytes`)
- `GET /health` -> `200 OK` (`323 bytes`)
- `GET /api/overview` -> `200 OK` (`8668 bytes`)
- `GET /api/youtube/status` -> `200 OK` (`3721 bytes`)
- `GET /api/instagram/status` -> `200 OK` (`2626 bytes`)
- `GET /api/tiktok/status` -> `200 OK` (`2059 bytes`)
- `GET /api/tiktok/taxonomy` -> `200 OK` (`3039 bytes`)
- `GET /api/accounts?platform=all` -> `200 OK` (`7439 bytes`, verified zero `password` / `email_password` / `otp` exposure)
- `POST /api/proxy/probe` -> `200 OK` (`{"connected": true, "provider": "DataImpulse", "exit_ip": "95.135.204.126", "latency_ms": 707.7, "sticky_session_id": "04e250de"}`)
- `POST /api/instagram/safety-check` -> `200 OK` (`LOW RISK`)

---

## 3. Verified Fix Applied During Live Testing

- **Proxy Credential Precedence in `unified_suite/orchestrator.py:140-169`**:
  - *Observed failure*: First live `POST /api/proxy/probe` returned `502 BAD GATEWAY` (`HTTP 407`) because root `.env` defines `PROXY_SERVER` without embedded credentials (split across `PROXY_USER`/`PROXY_PASS`) while `INSTAGRAM_PROXY`/`DEFAULT_PROXY`/`PROXY_GATEWAY` carry full URL auth.
  - *Fix*: Updated `SuiteCoordinator.probe_proxy()` to prefer full authenticated URLs first (`config.proxy_url`, `INSTAGRAM_PROXY`, `DEFAULT_PROXY`, `PROXY_GATEWAY`), or dynamically inject `PROXY_USER` + `PROXY_PASS` into `PROXY_SERVER` / `PROXY_HOST`. Re-verified live `200 OK` via `95.135.204.126` (`707.7ms`).

---

## 4. Security & Boundary Verification

- **No Webshare Implementation in `unified_suite/`**: `rg -i 'webshare' unified_suite` matched strictly 2 data-path filenames referencing legacy historical records (`tiktok_phone_webshare/data/...` and `instagram_phone_webshare/data/...`) — zero proxy configuration, provider code, fallback, or instructions.
- **Secret Redaction**: Tested in `TestProxyBridgeAndRedaction` (`redact_proxy_url`, `mask_contact`, `sanitize_account_record`) and confirmed over live `GET /api/accounts`.
- **Untested Interactive Browser Actions Over `:5080`**: Manual Playwright browser opens (`POST /api/browser/open`) and live YouTube campaign start/stop (`POST /api/youtube/campaign/start`) were not triggered in this verification turn (already tested inside `ig_ops_suite/tests` and existing running daemon `:5055`).
- **Remaining Operational Scope**: UI binds strictly to `127.0.0.1:5080` without user login/HTTPS; add reverse-proxy authentication and WSGI multi-worker Redis pub/sub before exposing beyond localhost.
