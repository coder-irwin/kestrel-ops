# Live End-to-End Demonstration

This walkthrough demonstrates the **Kestrel Ops Unified Operations Control Plane (`unified_suite/`)** running against live workspace data, DataImpulse proxy checks, and unified REST/SSE APIs.

---

## 1. Startup & Environment Setup

```bash
cd kestrel-ops
./unified_suite/start_unified.sh
# Or on macOS Finder: double-click unified_suite/START_UNIFIED_MAC.command
```
Open **`http://127.0.0.1:5080`** in your browser.

---

## 2. Live Executed Scenarios & Verified Outputs

### Scenario 1: Unified Health & Overview Aggregation (`GET /health`, `GET /api/overview`)
- **What Happens**: `SuiteCoordinator.get_overview()` queries `YouTubeAdapter`, `InstagramAdapter`, and `TikTokAdapter` concurrently while probing cached DataImpulse status.
- **Verified Response Excerpt (`GET /health`)**:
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

### Scenario 2: Live DataImpulse Egress Verification (`POST /api/proxy/probe`)
- **What Happens**: `validate_dataimpulse_proxy()` verifies `*.dataimpulse.com` host policy, injects `__cr.us;sessid.<8hex>`, and probes `http://api.ipify.org?format=json`.
- **Verified Log Observation**:
  `Proxy connectivity verified via 64.57.177.59. Latency: 1177.8ms`
- **Non-DataImpulse Rejection Check**: Sending any non-DataImpulse gateway returns `{"connected": false, "provider": "Unsupported", "status": "error"}` cleanly.

### Scenario 3: YouTube Telemetry & Daemon Coexistence (`GET /api/youtube/status`, **YouTube Suite** tab)
- **What Happens**: Checks whether standalone `yt_watch_engine` is active on `http://127.0.0.1:5055` (and delegates campaign start/stop there if active, or runs in-process otherwise), while loading historical metrics from `yt_watch_engine/results/session_summary.json`.
- **Verified Output Excerpt**:
  ```json
  "history_summary": {
    "average_watch_seconds": 113.7,
    "estimated_bandwidth_saved_mb": 5780.55,
    "failed_attempts": 51,
    "success_rate_percent": 94.9,
    "successful_views": 949,
    "total_attempts": 1000
  }
  ```

### Scenario 4: Instagram Safety Gate & Visible Browser Launch (`POST /api/instagram/safety-check`, `POST /api/browser/open`)
- **What Happens**: Re-evaluates `InstagramSafetyGate` (checking crash counts, recent errors, challenge flags, and DataImpulse health) before launching Playwright Chrome or Chromium with an isolated profile. Operators can also validate MXroute IMAP (`POST /api/instagram/test-mailbox`) before running email OTP registration workflows.

### Scenario 5: TikTok Passive Diagnostics & Error Taxonomy (`GET /api/tiktok/status`, `GET /api/tiktok/taxonomy`)
- **What Happens**: Renders all 15 centralized failure categories (`PROXY_AUTH_FAILURE`, `PLATFORM_APPLICATION_ERROR`, `CAPTCHA_REQUIRED`, `PLATFORM_ATTEMPT_LIMIT`, `AUXILIARY_FAILURE`, etc.) and lets operators launch an observation-only browser with optional redacted HAR capture.

### Scenario 6: Zero-Secret Unified Registry (`GET /api/accounts?platform=all`)
- **What Happens**: Merges YouTube session logs, Instagram created/phone account records, and TikTok verification records through `sanitize_account_record()` and `redact_proxy_url()`.
- **Security Guarantee Verified**: Zero `password`, `email_password`, `otp`, or unmasked proxy credentials appear anywhere in JSON responses (`test_unified_accounts_endpoint_contains_no_passwords`).
