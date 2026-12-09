# 03 — Module-by-Module Technical Reference

This document maps every active Python module across the workspace, its exact responsibilities, and cross-module dependencies.

---

## 1. Unified Control Plane (`unified_suite/`)

| Module | Primary Symbols | Responsibility |
|---|---|---|
| `unified_suite/app.py` | `app`, `get_coordinator()`, `start_server()` | Exposes web dashboard `/`, `/health`, `/api/overview`, `/api/events` (SSE), `/api/proxy/probe`, `/api/browser/*`, `/api/accounts`, `/api/youtube/*`, `/api/instagram/*`, `/api/tiktok/*`. |
| `unified_suite/orchestrator.py` | `SuiteCoordinator`, `_load_workspace_env()` | Aggregates YT/IG/TT adapters, manages `event_queue` SSE pub/sub, resolves DataImpulse credentials across `.env` files, and merges sorted registry records. |
| `unified_suite/proxy_bridge.py` | `redact_proxy_url()`, `mask_contact()`, `sanitize_account_record()`, `validate_dataimpulse_proxy()` | Enforces DataImpulse proxy policy, performs HTTP `api.ipify.org` egress checks with sticky session injection (`__cr.<country>;sessid.<id>`), and redacts all secrets/PII. |
| `unified_suite/adapters/youtube_adapter.py` | `YouTubeAdapter` | Probes `:5055` daemon; delegates campaigns or runs `yt_watch_engine` `asyncio.Semaphore` workers in-process; parses `session_summary.json` and redacted CSV history. |
| `unified_suite/adapters/instagram_adapter.py` | `InstagramAdapter` | Bridges `ig_ops_suite.core.*` (Safety Gate, Browser Manager, Network Validator, MXroute IMAP tester) and aggregates sanitized IG account records. |
| `unified_suite/adapters/tiktok_adapter.py` | `TikTokAdapter` | Loads `tiktok_shared` configuration, telemetry, rate limiter, and `ERROR_TAXONOMY` (`schema_version 2.0.0`), plus `get_tiktok_diagnostic_snapshot()` and HAR status. |

---

## 2. YouTube Automation Engine (`yt_watch_engine/`)

| Module | Primary Symbols | Responsibility |
|---|---|---|
| `yt_watch_engine/app.py` | `app`, `api_start_campaign()`, `api_stop_campaign()`, `api_test_proxy()` | Standalone Flask UI & SSE backend (`127.0.0.1:5055`). |
| `yt_watch_engine/config.py` | `BotConfig`, `RESULTS_DIR` | Dataclass defaults (`target_url`, `target_views`, `concurrency`, `120–122s` watch, `2.0x` speed, `force_low_quality=True`, viewports & User-Agent lists). |
| `yt_watch_engine/view_worker.py` | `run_single_view()` | Launches Playwright Chromium, normalizes `youtu.be/` URLs, applies stealth context args, manages `YouTubePlayerController` & `BehaviorEngine`, and halts cleanly if a verification challenge appears. |
| `yt_watch_engine/player_controller.py` | `YouTubePlayerController` | Enforces `tiny` (144p) video quality and playback rate to cut proxy bandwidth usage. |
| `yt_watch_engine/behavior_engine.py` | `BehaviorEngine` | Human-cadence cursor movement and scroll emulation during playback. |
| `yt_watch_engine/proxy_manager.py` | `ProxyManager` | Parses `http://user:pass@ip:port`, `socks5://...`, or `ip:port:user:pass` formats from gateway or `proxies.txt`. |
| `yt_watch_engine/session_tracker.py` | `SessionTracker`, `ViewSessionRecord` | Thread-safe writer updating `results/view_sessions_log.csv` and `results/session_summary.json`. |
| `yt_watch_engine/runner.py` | CLI runner | Non-web headless/headed execution entry point for YouTube campaigns. |

---

## 3. Instagram & Browser Control Core (`ig_ops_suite/`)

| Module | Primary Symbols | Responsibility |
|---|---|---|
| `ig_ops_suite/server.py` | `app`, `run_health_check()`, `start_server()` | Standalone Flask dashboard on `:5050` with `/health`, `/api/status`, `/api/tiktok/diagnostics`, and background DataImpulse quota monitoring every `120s`. |
| `ig_ops_suite/app.py` | `api_account_create()`, `api_batch_register()`, `api_test_mailbox()` | Full signup & Excel batch interface using `AccountCreationManager` + `MXRouteIMAPReader` + `SMSPoolClient`. |
| `ig_ops_suite/cli.py` & `service_manager.py` | `cmd_start`, `cmd_stop`, `cmd_restart`, `cmd_doctor` | Service lifecycle CLI (`./instagram start|stop|restart|status|logs|doctor`). |
| `ig_ops_suite/core/config.py` | `InstagramConfig` | Validated `.env` settings for ports, timeouts (`BROWSER_*_TIMEOUT_MS`), rate limits, and profile directories. |
| `ig_ops_suite/core/browser_manager.py` | `BrowserManager`, `PLATFORM_PRESETS`, `get_unified_diagnostic_report()` | Detects Chromium/Chrome/Edge/Brave/Firefox/WebKit, launches isolated manual windows, captures scrubbed HARs & passive TikTok snapshots. |
| `ig_ops_suite/core/network.py` | `NetworkValidator`, `build_session_proxy()`, `classify_proxy_error()` | DNS pre-flight checks, DataImpulse sticky sessions (`;sessid.<id>`), auth/quota error classification, and latency tracking. |
| `ig_ops_suite/core/safety_gate.py` | `InstagramSafetyGate` | Persists risk score (`0–100`) and tier (`LOW_RISK`, `CAUTION`, `STOP`) across crashes, proxy errors, and rate limits. |
| `ig_ops_suite/core/rate_limiter.py` | `RateLimiter` | Bounded concurrency, backoff retries, and endpoint circuit breakers. |
| `ig_ops_suite/core/state.py` | `StateManager` | Atomic temp-file-swap writes to `data/instagram_state.json`. |

---

## 4. TikTok Shared Reliability Core (`tiktok_shared/`)

| Module | Primary Symbols | Responsibility |
|---|---|---|
| `tiktok_shared/config.py` | `TikTokSharedConfig`, `TimeoutPolicy` | Reads `.env` safely without polluting `os.environ` with `HTTP_PROXY` globals. |
| `tiktok_shared/error_classifier.py` | `ERROR_TAXONOMY`, `classify_failure()`, `classify_proxy_error()`, `classify_diagnostic_event()` | Classifies 15 error categories into `severity`, `source`, `retry_policy`, `hard_stop`, and `recommended_action`. |
| `tiktok_shared/proxy_manager.py` | `DataImpulseProxyManager`, `ProxyDiagnosticReport`, `diagnose_dns()` | Probes DataImpulse egress IP, ASN classification (residential vs datacenter hints), city/region, and HTTP `407` quota checks. |
| `tiktok_shared/circuit_breaker.py` | `CircuitBreaker` | `CLOSED` -> `OPEN` -> `HALF_OPEN` state machine with `trip_open()` for immediate restriction stops. |
| `tiktok_shared/rate_limiter.py` | `SharedRateLimiter` | Per-account and destination quotas + persistent restriction cooldowns. |
| `tiktok_shared/manual_observer.py` | `ManualDiagnosticObserver` | Passive 5-layer DOM/network observer recording sanitized `/passport/` HTTP status distributions and CAPTCHA/attempt-limit banners without reading inputs/cookies/OTPs. |
| `tiktok_shared/session_manager.py` | `SessionManager` | Tracks TTL expiration for isolated vs persistent sessions. |
| `tiktok_shared/structured_logger.py` & `telemetry.py` | `mask_destination()`, `TikTokTelemetry` | PII masking and thread-safe telemetry aggregation. |

---

## 5. Standalone Runners Consumed for Unified Registry (`*_webshare/`, `poc_script_tiktok/`)

- `instagram_phone_webshare/app.py`: Phone-based semi-automated Instagram verification runner writing `data/instagram_phone_accounts.json`.
- `tiktok_phone_webshare/app.py`: TikTok phone/email verification workflow runner consuming `tiktok_shared` and writing `data/tiktok_phone_accounts.json`.
- `poc_script_tiktok/app.py` & `json_manager.py`: Standardized TikTok HTTP controller writing `data/tiktok_accounts_record.json`.
