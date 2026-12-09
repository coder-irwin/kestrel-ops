# Product Overview: Kestrel Ops Unified Operations Control Plane

**Kestrel Ops Unified Suite** (`unified_suite/`) consolidates three standalone Playwright browser automation and telemetry repositories—**YouTube View Engine (`yt_watch_engine`)**, **Instagram Suite (`ig_ops_suite` + `instagram_phone_webshare`)**, and **TikTok Diagnostic & Verification Core (`tiktok_shared` + `poc_script_tiktok` + `tiktok_phone_webshare`)**—into **one single-page web dashboard and REST/SSE API on port `5080`**.

---

## Layer A: Non-Technical Explanation (For Business & Ops Decision-Makers)

### What It Does
Previously, operators had to jump across separate terminal scripts, ports (`5050`, `5055`, standalone HTTP servers), CSV exports, and browser launchers to monitor YouTube campaigns, Instagram health/accounts, and TikTok network diagnostics. **Kestrel Ops Control Plane** brings all of them into one dark operational console:

1. **One Dashboard for Three Platforms**: Switch smoothly between **Overview & Registry**, **YouTube Suite**, **Instagram Suite**, and **TikTok Diagnostics** without leaving a single browser tab.
2. **Real-Time Proxy Health & Bandwidth Efficiency**: Verify DataImpulse residential egress IPs and latency in one click, while tracking YouTube 144p bandwidth savings (`5,780.55 MB` saved across `1,000` logged sessions in `yt_watch_engine/results/`).
3. **Safety Gates Before Browser Launches**: Evaluates observable proxy health, crash counts, and enforcement challenges *before* opening isolated manual Chrome or Chromium sessions.
4. **Zero Secret Leaks**: The unified registry displays account runs, proxy exit IPs, and timestamps cleanly while automatically masking email/phone PII and stripping passwords, OTPs, and cookies.

---

## Layer B: Technical Explanation (For Engineers & Architects)

### How the Architecture Works
Note that this workspace is a **Playwright browser automation & operational telemetry system**, not an LLM-agent workflow:
- **Facade Coordinator (`unified_suite/orchestrator.py`)**: Instantiates three platform adapters (`YouTubeAdapter`, `InstagramAdapter`, `TikTokAdapter`) behind a thread-safe `queue.Queue` SSE event bus (`/api/events`).
- **Coexistence-Safe Bridge Pattern**:
  - `YouTubeAdapter` detects if standalone `yt_watch_engine` (`http://127.0.0.1:5055`) is already active: if yes, it delegates campaign start/stop requests transparently; if no, it executes `yt_watch_engine`'s `asyncio.Semaphore` worker pipeline in-process.
  - `InstagramAdapter` reuses `ig_ops_suite/core/` (`safety_gate`, `browser_manager`, `network_validator`, `rate_limiter`, `telemetry`, `mxroute_client`) with isolated `sys.path` wiring.
  - `TikTokAdapter` integrates `tiktok_shared` (`TikTokSharedConfig`, `DataImpulseProxyManager`, `SharedRateLimiter`, `SessionManager`, 15-category `ERROR_TAXONOMY`) alongside real-time passive `/passport/` diagnostic snapshots and scrubbed HAR metadata.
- **Redaction & Proxy Bridge (`unified_suite/proxy_bridge.py`)**: Enforces DataImpulse-only validation (`*.dataimpulse.com`) on unified probes, masks embedded credentials (`redact_proxy_url`), masks emails/phones (`mask_contact`), and strips secret keys (`sanitize_account_record`).

---

## Audited Feature Inventory Across Repositories

| Module / Capability | Status | Backing Component |
|---|---|---|
| **Unified 4-tab Web UI & SSE Live Stream (`:5080`)** | Implemented & Tested | `unified_suite/app.py`, `templates/index.html`, `static/app.js` |
| **YouTube Campaign Controls + 144p History Tracker** | Implemented & Tested | `unified_suite/adapters/youtube_adapter.py`, `yt_watch_engine/` |
| **Instagram Safety Gate, Profile Controls & MXroute IMAP Tester** | Implemented & Tested | `unified_suite/adapters/instagram_adapter.py`, `ig_ops_suite/core/` |
| **TikTok Shared Diagnostics, Circuit Breaker & Error Taxonomy (15 classes)** | Implemented & Tested | `unified_suite/adapters/tiktok_adapter.py`, `tiktok_shared/` |
| **Multi-Engine Playwright Launcher (Chrome & Chromium via DataImpulse)** | Implemented | `ig_ops_suite/core/browser_manager.py` |
| **Sanitized Cross-Platform Registry (`GET /api/accounts`)** | Implemented & Tested | `unified_suite/proxy_bridge.py` (`sanitize_account_record`) |
| **Standalone Backward Compatibility** | Preserved | `5050` (`instagram_suite`), `5055` (`yt_bot`), and CLI scripts remain intact |
| **Dashboard Authentication / HTTPS** | Not Included | Localhost (`127.0.0.1`) operator bind; reverse proxy/auth recommended for remote access |
