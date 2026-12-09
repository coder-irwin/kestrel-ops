# TikTok Signup Investigation & Reliability Report
**Error Investigated**: `Maximum number of attempts reached. Try again later.` (triggered after clicking `Send code` on `/signup`)  
**Workspace**: `tiktok_phone_webshare`

> **Historical Investigation Record**: The directory name `tiktok_phone_webshare` is retained solely for path compatibility. Any reference in Section 1 below to the secondary Webshare proxy endpoint documents the Phase 1 historical root-cause findings prior to complete Webshare removal in Phase 2 and Phase 4B; zero Webshare configuration, code, or credentials remain active. DataImpulse is the sole supported proxy provider.

---

## 1. Phase 1: Empirical Root-Cause Analysis

Direct diagnostic inspection of `tiktok_phone_webshare` (and secondary tooling `poc_script_tiktok`) established the following verified findings:

1. **Direct (Non-Proxy) Host Connectivity & Geo-Timezone**:
   - Probing `https://www.tiktok.com/signup/phone-or-email/email` with supported Playwright Chromium (`159.0.8154.6`) without a proxy timed out at `30000ms` because direct access to `tiktok.com` from the host network (`Asia/Calcutta`) is blocked/unreachable.
   - Routing via a US sticky residential DataImpulse proxy loaded the signup page (`HTTP 200 OK` in `10717.2ms`) with `Send code` visible and **no** initial attempt-limit banner (`max_attempts_visible=False`). Thus, `"Maximum number of attempts reached. Try again later."` is returned **server-side** after verification submission, not from page load or client-side validation.
2. **Per-Request IP Rotation Mid-Session (`has_sessid: False`) & Non-Residential ASNs**:
   - Previously, `tiktok_phone_webshare/app.py` connected to `gw.dataimpulse.com:823` without a `;sessid.<id>` session parameter. Three consecutive HTTP probes rotated through three distinct exit IPs (`165.140.26.56`, `174.180.13.189`, `109.175.138.174`), and two consecutive `ipinfo.io` probes shifted from `64.204.233.93` (Seattle, `AS21743 Atlas Networks Corporation`) to `63.209.65.202` (Industry, CA, `AS3356 Level 3 Parent, LLC` — a Tier-1 datacenter/transit backbone ASN).
   - Meanwhile, the secondary Webshare proxy (`p.webshare.io:80`) returned `HTTP 402 Payment Required` (quota exhausted).
   - When sticky session `phase1geo` was tested, the second consecutive connection hit `[SSL: UNEXPECTED_EOF_WHILE_READING]`, indicating intermittent proxy tunnel drops.
   - Rotating exit IPs between page load (`webmssdk.js` / `secsdk-lastest.umd.js` telemetry initialization) and clicking `Send code`, combined with shared proxy pool IPs and transit ASNs, triggers TikTok's server-side anti-abuse risk scoring even with a previously unused phone number or email.
3. **Browser Version Contradiction, Host Timezone Leak & Stealth Tampering**:
   - The previous `stealth_engine.py` (in both `tiktok_phone_webshare` and `poc_script_tiktok`) hardcoded `Chrome/131.0.0.0` in `user_agent` while the installed binaries are `Google Chrome 158.0.8127.89` and `Playwright Chromium 159.0.8154.6` (a 27–28 major version mismatch against native `Sec-CH-UA` headers).
   - It injected JS overrides for `navigator.webdriver`, `window.chrome`, WebGL vendor/renderer strings, `navigator.platform` / `hardwareConcurrency` / `deviceMemory`, and XOR canvas noise (`HTMLCanvasElement.prototype.toDataURL`), plus `--disable-blink-features=AutomationControlled`.
   - `tiktok_phone_webshare/app.py` also created contexts without `timezone_id`, leaking the host's `Asia/Calcutta` timezone directly into ByteDance's client SDKs (`Console error: Timezone "Asia/Calcutta" not found`) alongside a US IP.
4. **Blind Post-Submit Handling & Missing Guardrails**:
   - After clicking `Send code`, `app.py` slept `2.0s` and unconditionally recorded `SUBMITTED_WAITING_OTP` without reading HTTP status codes (`429`, `403`, `/passport/web/` JSON errors) or DOM messages (`Maximum number of attempts reached. Try again later.`), and logged plaintext passwords to stdout and `data/accounts.txt`.

---

## 2. Implemented Architecture (Phases 2–5)

| Deliverable | File | Purpose |
|---|---|---|
| Supported Browser Lifecycle | `browser_manager.py` | Launches supported Chrome / Chromium (`--disable-blink-features=AutomationControlled` removed), aligns `timezone_id` and `locale` using Playwright's supported context API, attaches `console`, `requestfailed`, `response`, and `crash` observers, enforces clean `close()`, and inspects post-submit DOM + HTTP outcomes without retrying lockouts. |
| Deprecated Stealth Shim | `stealth_engine.py` | Removed all WebDriver concealment, canvas XORing, WebGL/UA/navigator spoofing (`get_stealth_script()` returns `""`). |
| Proxy Diagnostics | `proxy_diagnostics.py` | Performs DNS pre-flight checks (`socket.getaddrinfo`), DataImpulse sticky session pinning (`;sessid.<8hex>;sessttl.30`), error classification (`402_QUOTA_EXHAUSTED`, `407_AUTH_FAILED`, `407_TRAFFIC_EXHAUSTED`, `DNS_FAILED`, `SSL_EOF`, `TIMEOUT`), transient probe backoff, and `ipinfo.io` geolocation/ASN reputation classification. |
| Rate-Limit & Attempt Guard | `rate_limiter.py` | Handles HTTP `429` (`Retry-After` seconds & HTTP-date), transient exponential backoff + jitter, duplicate-submission blocking, per-account and per-destination hashed sliding-window quotas, `CircuitBreaker` (`CLOSED` → `OPEN` → `HALF_OPEN`), and non-retryable `AttemptLimitReachedError` lockouts. |
| Structured Logging | `structured_logger.py` | Writes sanitized JSONL events (`logs/tiktok_events.jsonl`) and rotating logs (`logs/tiktok_app.log`), redacting passwords, OTPs, cookies, tokens (`msToken`, `X-Bogus`, `Bearer`), proxy credentials, and masking phones/emails. |
| Updated Entrypoint | `app.py` | Integrates `VerificationRateLimiter`, `resolve_sticky_proxy`, `ManagedPlaywrightSession`, sanitized JSON telemetry (`data/tiktok_phone_accounts.json`), and halts automation with manual signup instructions when TikTok enforces an attempt limit or block. |
| Regression Tests | `tests/test_tiktok_tool.py` | Automated `unittest` suite using local `ThreadingHTTPServer` mock endpoints and headless Chromium. |

---

## 3. Verification Results

- **Live Sticky Proxy Check** (`resolve_sticky_proxy(session_id='verify01', country='us')`):
  - `provider`: `"DataImpulse Sticky Residential"`
  - `dns_ok`: `true`
  - `exit_ip`: `"95.164.111.62"` (`New York City, US`, `AS53856 NJ IX`, `timezone: "America/New_York"`)
  - `ip_reputation_risk`: `"RESIDENTIAL_OK"`, `latency_ms`: `1584.2`
- **Syntax Check & Regression Suite** (`py_compile *.py tests/*.py && python -m unittest discover -s tests -v`):
  - **6 tests ran in `7.455s` — `OK` (`0` failures, `0` errors, `0` skips)**:
    1. `test_no_stealth_or_webdriver_concealment`
    2. `test_secret_and_pii_sanitization`
    3. `test_sticky_proxy_formatting_and_asn_diagnostics`
    4. `test_rate_limiter_429_attempt_limit_duplicate_quotas_and_circuit_breaker`
    5. `test_playwright_detects_attempt_limit_after_send_code_without_retry`
    6. `test_end_to_end_signup_halts_on_attempt_limit_and_refuses_retry`

---

## 4. Recommended Operational Guidance

Because TikTok's server-side risk engine (`webmssdk.js` / `secsdk-lastest.umd.js`) actively restricts automated Playwright browser sessions on shared residential proxy exit IPs with `"Maximum number of attempts reached. Try again later."`:
1. **Do not bypass or retry automated OTP requests** after an attempt limit is returned, and **do not rotate proxy IPs** to evade rate limits.
2. Wait out TikTok's cooldown (typically 30–60+ minutes) on any previously flagged phone number, email, or exit IP.
3. For real account onboarding, use **TikTok's supported manual signup flow** in a standard non-automated consumer Chrome browser or the official TikTok mobile app over a clean consumer ISP connection.
