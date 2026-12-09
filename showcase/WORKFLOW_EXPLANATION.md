# Workflow & Execution Lifecycle

This document explains how operator triggers in the unified interface map to backend validation, platform execution, hard stops, and telemetry updates.

See workflow diagrams:
- [03_agent_workflow.md](diagrams/03_agent_workflow.md)
- [04_tool_execution_flow.md](diagrams/04_tool_execution_flow.md)
- [05_data_flow.md](diagrams/05_data_flow.md)

---

## Workflow 1: Cross-Platform DataImpulse Proxy Verification
1. **Trigger**: Operator clicks **Probe DataImpulse** (or `/api/proxy/probe`).
2. **Validation**: `validate_dataimpulse_proxy()` ensures hostname includes `dataimpulse.com`, attaches country + sticky `sessid`, and contacts `api.ipify.org`.
3. **Result**: Publishes an SSE event (`[PROXY] DataImpulse Probe`) with masked gateway URL, exit IP, and latency—or explicit HTTP `407` quota guidance.

---

## Workflow 2: YouTube Automated Viewing Campaign
1. **Trigger**: Operator submits target URL, view count, concurrency (`1–20`), watch bounds (`30s+`), speed (`1.0x/1.5x/2.0x`), and `144p` checkbox -> `POST /api/youtube/campaign/start`.
2. **Bridge Decision**: `YouTubeAdapter` probes `127.0.0.1:5055`. If standalone `yt_watch_engine` is running, delegates over HTTP; otherwise runs `yt_watch_engine/view_worker.py` in a background thread using `asyncio.Semaphore`.
3. **Challenge Handling**: As observed in `yt_watch_engine/results/`, if YouTube presents an anti-bot verification challenge, `view_worker.py` stops that session cleanly (`YouTube anti-bot verification challenge appeared during playback. Stopping session cleanly.`) rather than attempting to bypass it.
4. **Persistence**: Appends CSV & summary JSON in `yt_watch_engine/results/`, immediately visible in the unified registry table.

---

## Workflow 3: Instagram Safety Gate & Manual Browser Workflow
1. **Trigger**: Operator clicks **Re-Assess Safety Gate** or **Open Instagram Signup**.
2. **Pre-Flight Check**: `InstagramSafetyGate.evaluate()` inspects crash count, recent error counts, enforcement challenges, and live DataImpulse connectivity (`LOW RISK` >= 80, `CAUTION` >= 50, `STOP` < 50).
3. **Browser Launch**: If `browser_manager` detects Chrome/Chromium and proxy rules pass, opens an isolated profile (`ig_ops_suite/data/browser_profile/<engine>`) for manual interaction.
4. **Mailbox Check**: Operators can verify MXroute IMAP (`test-mailbox`) before launching email OTP registration workflows.

---

## Workflow 4: TikTok Passive Diagnostics & Hard-Stop Taxonomy
1. **Trigger**: Operator clicks **Open TikTok Signup** (optionally toggling **Capture redacted HAR diagnostics**) or inspects **TikTok Diagnostics**.
2. **Passive Observation**: `browser_manager` + `tiktok_shared/error_classifier.py` track HTTP statuses, `/passport/` responses, and auxiliary telemetry without reading inputs, cookies, passwords, or OTPs.
3. **Error Taxonomy Enforcement (`15` categories)**:
   - **Hard Stops (`hard_stop: True`)**: `PROXY_AUTH_FAILURE`, `HTTP_FORBIDDEN`, `PLATFORM_ATTEMPT_LIMIT`, `PLATFORM_APPLICATION_ERROR`, `CAPTCHA_REQUIRED`, `BROWSER_DISCONNECTED`, `HTTP_RATE_LIMIT`, `UNKNOWN_PLATFORM_ERROR`.
   - **Safe Infra Retry (`SAFE_INFRA_RETRY`)**: `BROWSER_INITIALIZATION`, `NAVIGATION_TIMEOUT`, `DNS_FAILURE`, `PROXY_CONNECTION_FAILURE`.
   - **Isolated Noise (`AUXILIARY_FAILURE`)**: Telemetry/CORS failures (`mon16-*`) prevented from polluting signup root-cause metrics.
