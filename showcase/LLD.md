# Low-Level Architecture (LLD)

See diagram: [02_low_level_architecture.md](diagrams/02_low_level_architecture.md).

---

## Module Internals & Data Contracts

### 1. `unified_suite/proxy_bridge.py`
- `redact_proxy_url(proxy_url: str) -> str`: Parses `scheme://user:pass@host:port` and rewrites username as `first4***` while stripping password completely.
- `mask_contact(value: str) -> str`: Masks local part of emails (`alice.turner@example.com` -> `al***r@example.com`) and leaves only last 4 digits of phone strings (`***0101`).
- `sanitize_account_record(rec: dict, platform: str) -> dict`: Emits strictly `platform`, `timestamp`, `mode`, `username`, `contact_masked`, `status`, `outcome`, `browser`, `exit_ip` — dropping `password`, `email_password`, `otp`, and session cookies.
- `validate_dataimpulse_proxy(proxy_url: str, country: str = "us", timeout_sec: float = 8.0) -> dict`: Rejects non-`*.dataimpulse.com` hosts (`400`/`502`), appends `__cr.<country>;sessid.<8hex>` when missing, sends Proxy-Authorization header to `http://api.ipify.org?format=json`, and returns exit IP + latency or HTTP `407` remediation hint.

### 2. `unified_suite/adapters/youtube_adapter.py`
- `_probe_standalone_daemon()`: Probes `http://127.0.0.1:5055/api/status` (`0.6s` timeout). If `200 OK`, `start_campaign` / `stop_campaign` delegate over HTTP cleanly without fighting port `5055` or launching duplicate campaigns.
- `get_history_summary()` / `get_recent_sessions()`: Reads `yt_watch_engine/results/session_summary.json` and tails CSV rows while passing `proxy_server` through `redact_proxy_url()`.
- In-process runner fallback: Spawns daemon thread with dedicated `asyncio` event loop and `asyncio.Semaphore(concurrency)` running `run_single_view()` from `yt_watch_engine/view_worker.py`.

### 3. `unified_suite/adapters/instagram_adapter.py`
- `_ensure_ig_imports()`: Ensures `ig_ops_suite/` resolves `core.config`, `core.browser_manager`, `core.network`, `core.notifier`, `core.rate_limiter`, `core.safety_gate`, `core.state`, `core.telemetry`, and `core.account_creator`.
- Combines records from `ig_ops_suite/data/created_accounts.json` and `instagram_phone_webshare/data/instagram_phone_accounts.json` via `sanitize_account_record(..., "Instagram")`.
- Exposes `test_mailbox()` delegating directly to `MXRouteIMAPReader`.

### 4. `unified_suite/adapters/tiktok_adapter.py`
- Uses explicit package imports (`from tiktok_shared.config import TikTokSharedConfig`, `from tiktok_shared.error_classifier import ERROR_TAXONOMY, DIAGNOSTIC_SCHEMA_VERSION`, `from tiktok_shared.proxy_manager import DataImpulseProxyManager`, etc.) plus live snapshots from `core.browser_manager` (`get_tiktok_diagnostic_snapshot`, `get_latest_redacted_har`, `get_unified_diagnostic_report`).
- Reads sanitized summaries from `tiktok_phone_webshare/data/tiktok_phone_accounts.json` and `poc_script_tiktok/data/tiktok_accounts_record.json`.

### 5. Accessibility & Frontend Pattern (`unified_suite/templates/index.html`, `static/`)
- **Accessible Tabs**: Initial inactive `<section role="tabpanel">` elements render with HTML `hidden`; `selectTab()` updates `aria-selected`, `tabIndex` (`0` vs `-1`), and `hidden`, with `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard navigation. Active tab underline uses `::after` `border-block-end` tied to `[aria-selected="true"]`.
- **Responsive Tables**: Registry and taxonomy tables sit inside `.table-wrapper` (`tabindex="0"`, `role="region"`, `aria-labelledby`, `container-type: inline-size`) with sticky `thead`.
- **XSS Prevention**: DOM updates in `app.js` use `textContent` and `document.createElement` strictly—zero raw `innerHTML` concatenation.
