# 05 — End-to-End Application Workflows

See visual diagrams:
- [03_tool_integration_sequence.md](diagrams/03_tool_integration_sequence.md)
- [04_error_recovery_workflow.md](diagrams/04_error_recovery_workflow.md)
- [05_youtube_bridge_workflow.md](diagrams/05_youtube_bridge_workflow.md)

---

## Workflow 1: Unified Overview & Live Telemetry Initialization

1. **Trigger**: Operator opens `http://127.0.0.1:5080/` in browser.
2. **Processing Sequence**:
   - Browser fetches `/` (`200 OK`, `15027 bytes`), loads `styles.css` and `app.js`.
   - `app.js` opens `new EventSource('/api/events')` and fires parallel requests: `GET /api/overview?refresh=false`, `GET /api/accounts?platform=all`, `GET /api/tiktok/taxonomy`.
   - `SuiteCoordinator.get_overview()` queries cached Instagram `NetworkValidator`, `InstagramSafetyGate`, `BrowserManager`, `TikTokAdapter`, and `YouTubeAdapter` (`_probe_standalone_daemon` + `session_summary.json`).
3. **Output**: Dashboard renders platform cards, masked proxy IP, Safety Gate score, 15-row error taxonomy, and up to 100 latest sanitized execution rows.
4. **Failure Behavior**: If `network_validator` cache misses or proxy is offline, `SafetyGate` drops score (`-40`) while the UI stays responsive and displays offline/warning pills.

---

## Workflow 2: YouTube Automated Viewing Campaign

1. **Trigger**: Operator fills URL, `target_views`, `concurrency` (`1–20`), `min_watch` (`>=30s`), `max_watch`, `playback_rate`, `force_144p`, and clicks **Start YouTube Campaign** (`POST /api/youtube/campaign/start`).
2. **Routing**:
   - **Branch A (`:5055` daemon active)**: `YouTubeAdapter._probe_standalone_daemon()` detects `http://127.0.0.1:5055/api/status` and forwards payload via `POST` to `:5055/api/campaign/start`.
   - **Branch B (Standalone inactive)**: Spawns daemon thread -> `asyncio.Semaphore(concurrency)` -> `run_single_view()`.
3. **Internal Execution (`view_worker.py`)**:
   - Selects proxy (`ProxyManager.get_proxy(rotate=True)`).
   - Launches Playwright Chromium with `get_randomized_browser_args()` + viewport/User-Agent diversity.
   - Normalizes `youtu.be/<id>` URLs -> `youtube.com/watch?v=<id>`.
   - Sets video quality to `tiny` (144p) and playback rate (`2.0x`), emulating human mouse/scroll moves.
   - **Challenge Safety Guard**: If YouTube displays an anti-bot verification challenge, logs `WARNING` and terminates that session cleanly (`Stopping session cleanly`) without attempting bypasses.
4. **Output**: Appends `ViewSessionRecord` to `yt_watch_engine/results/view_sessions_log.csv` and recalculates `session_summary.json`.

---

## Workflow 3: Instagram Safety Assessment & Manual Signup Browser

1. **Trigger**: Operator clicks **Re-Assess Safety Gate** (`POST /api/instagram/safety-check`) or **Open Instagram Signup** (`POST /api/browser/open`).
2. **Sequence**:
   - `NetworkValidator.check_connectivity(use_cache=False)` probes DataImpulse proxy.
   - `InstagramSafetyGate.evaluate({"proxy_error": ...})` starts at `100`, subtracts points for consecutive crashes (`-20` or `-55`), proxy errors (`-40`), rate limits (`-60`), or frequent errors (`-10` or `-25`), and persists to `ig_ops_suite/data/instagram_state.json`.
   - `browser_manager.launch_manual_browser()` verifies runtime presence (`chromium`/`chrome`) and opens a visible isolated window at `https://www.instagram.com/accounts/emailsignup/`.
3. **Output**: `200 OK` JSON + `[INSTAGRAM]` SSE event; window remains under direct human control for typing and CAPTCHA/OTP steps.

---

## Workflow 4: TikTok Passive Diagnostic Session & Error Classification

1. **Trigger**: Operator optionally checks **Capture redacted HAR diagnostics** and clicks **Open TikTok Signup** (`POST /api/browser/open` with `platform: "tiktok_signup"`).
2. **Sequence**:
   - Opens isolated Chromium/Chrome window at `https://www.tiktok.com/signup` with passive network/DOM monitoring enabled.
   - `tiktok_shared/error_classifier.py` separates core `/passport/` failures (e.g., `error_code 7` -> `PLATFORM_APPLICATION_ERROR` with `hard_stop=True`, HTTP `429` -> `COOLDOWN_ONLY`) from telemetry/analytics noise (`mon16-*` -> `AUXILIARY_FAILURE`).
3. **Output**: Sanitized counts (`http_status_counts`, `recent_network_events`, scrubbed HAR summary) returned by `GET /api/tiktok/status` with zero cookies, tokens, passwords, or OTPs recorded.
