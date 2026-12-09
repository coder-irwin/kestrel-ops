# Business Problem & Operational Value

## The Problem: Tool Sprawl Across Browser Automation Workflows

Teams running multi-platform browser QA, media-playback telemetry, or residential-proxy verification workflows frequently accumulate separate scripts per social network:
- One dashboard for YouTube viewing metrics (`yt_watch_engine` on port `5055`)
- Another server for Instagram safety gates & account logs (`ig_ops_suite` on port `5050`)
- Standalone scripts (`tiktok_phone_webshare`, `poc_script_tiktok`, `manual_dashboard.py`) with their own ephemeral HTTP servers and different `.env` conventions

### Operational Pain Points Solved
1. **Fragmented Operator Visibility**: Checking whether residential proxy credits are healthy, whether a Chrome session is open, or why a platform rejected an endpoint required checking three UIs and multiple terminal logs.
2. **Duplicate Error Handling & Inconsistent Stops**: Without a shared error taxonomy (`tiktok_shared/error_classifier.py`), transient DNS timeouts looked identical to hard platform denials (`HTTP 429`, `error_code 7`, CAPTCHA gates), tempting teams into noisy retries.
3. **Accidental Secret Exposure**: Exporting raw account files or logs often risked leaking plaintext passwords, `email_password`, OTPs, or proxy credentials across UIs.
4. **Bandwidth Cost Overhead**: Running full-HD headless browsers over metered residential proxies multiplies per-session GB spend vs forcing 144p playback (`yt_watch_engine`) and passive observation modes.

---

## How Kestrel Ops Control Plane Solves This

- **Single Control Surface**: One localhost UI (`:5080`) exposes Overview KPIs, YouTube Campaign Control, Instagram Safety Gate + IMAP verification, TikTok Diagnostics + Error Taxonomy, and sanitized history.
- **Safety-First Guardrails**: Explicit `hard_stop` categories immediately halt automation and surface structured explanations on `CAPTCHA_REQUIRED`, `PLATFORM_ATTEMPT_LIMIT`, `PROXY_AUTH_FAILURE` (HTTP `407`), or `PLATFORM_APPLICATION_ERROR` rather than attempting workarounds.
- **DataImpulse Standardization**: Proxy probing (`POST /api/proxy/probe`) enforces DataImpulse residential gateways with sticky `sessid` formatting and credential redaction.
- **Bandwidth Telemetry**: Surfaces directly measured savings (`5,780.55 MB` estimated bandwidth saved across `1,000` recorded YouTube sessions at `94.9%` historical completion rate).

---

## Measured Metrics vs Target Engagement KPIs

- **Measured Historical Data (`yt_watch_engine/results/session_summary.json`)**: `1,000` recorded attempts, `949` successful views (`94.9%`), `113.7s` average watch duration, `5,780.55 MB` estimated bandwidth saved.
- **Measured Proxy Egress Check (Live Test Run)**: Verified `DataImpulse` gateway egress IP `64.57.177.59` in `1177.8ms`.
- **Potential Commercial KPIs** *(for client engagements—never pre-claimed)*: Operator triage time saved via unified UI, proxy GB reduction via low-bitrate optimization, and reduction in accidental retry storms after adopting structured error classification.
