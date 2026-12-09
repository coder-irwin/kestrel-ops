# 01 — Complete Repository Structure

Top-level workspace directory: `kestrel-ops`

```text
kestrel_work/
├── .env                                # Local runtime secrets (untracked)
├── .env.example                        # Safe configuration template for new developers
├── .venv/                              # Shared Python 3.14.5 virtual environment
├── requirements.txt                    # Unified Python dependency specification
├── README.md                           # Root repository overview & quickstart
│
├── unified_suite/                      # Unified Single-Interface Control Plane (:5080)
│   ├── __init__.py
│   ├── app.py                          # Flask HTTP/SSE server & API endpoints
│   ├── orchestrator.py                 # SuiteCoordinator orchestrating YT, IG, TT & SSE queue
│   ├── proxy_bridge.py                 # DataImpulse probe + credential/PII sanitization utilities
│   ├── start_unified.sh                # Linux/macOS launcher script
│   ├── START_UNIFIED_MAC.command       # macOS Finder double-click launcher
│   ├── Start_Windows.bat               # Windows batch launcher
│   ├── adapters/
│   │   ├── __init__.py
│   │   ├── youtube_adapter.py          # Bridges :5055 daemon or runs yt_watch_engine in-process
│   │   ├── instagram_adapter.py        # Bridges ig_ops_suite.core + IMAP + accounts
│   │   └── tiktok_adapter.py           # Bridges tiktok_shared taxonomy, telemetry & HAR snapshots
│   ├── templates/
│   │   └── index.html                  # Accessible 4-tab dark operational dashboard
│   ├── static/
│   │   ├── styles.css                  # CSS variables, color-scheme: dark, responsive tables
│   │   └── app.js                      # ARIA tab switching, SSE client, XSS-safe DOM updates
│   └── tests/
│       └── test_unified_suite.py       # Unit + API + secret-redaction contract suite (8 tests)
│
├── yt_watch_engine/                   # Standalone YouTube View Automation Suite (:5055)
│   ├── app.py                          # Standalone Flask UI + SSE server
│   ├── config.py                       # BotConfig dataclass (URLs, concurrency, 144p, viewports)
│   ├── runner.py                       # CLI campaign entry
│   ├── view_worker.py                  # Playwright async playback worker + challenge stop guard
│   ├── player_controller.py            # Quality 144p / playback rate controls
│   ├── behavior_engine.py              # Mouse & scroll timing helpers
│   ├── stealth_context.py              # Chromium launch args & context tweaks
│   ├── proxy_manager.py                # Proxy parsing & rotation loader
│   ├── session_tracker.py              # Thread-safe CSV & summary JSON reporter
│   ├── results/                        # view_sessions_log.csv & session_summary.json
│   └── Start_Mac.command / Start_Linux.sh / Start_Windows.bat
│
├── ig_ops_suite/          # Standalone Instagram & Shared Browser Suite (:5050)
│   ├── server.py                       # Standalone HTTP backend (:5050) + HAR & Safety Gate UI
│   ├── app.py                          # Full signup + Excel batch Flask app
│   ├── cli.py & service_manager.py     # `instagram start|stop|restart|status|logs|doctor`
│   ├── instagram_engine.py             # Playwright Instagram automation engine
│   ├── mxroute_client.py               # IMAP OTP email reader
│   ├── smspool_client.py               # SMSPool verification API client
│   ├── core/
│   │   ├── config.py                   # InstagramConfig & env loader
│   │   ├── browser_manager.py          # Multi-browser launcher, presets & TikTok HAR diagnostics
│   │   ├── network.py                  # DNS, DataImpulse sticky sessions & IP diagnostics
│   │   ├── safety_gate.py              # Persistent LOW_RISK / CAUTION / STOP evaluator
│   │   ├── rate_limiter.py             # Concurrency & endpoint circuit breakers
│   │   ├── state.py                    # Atomic JSON persistence (data/instagram_state.json)
│   │   ├── telemetry.py                # Request/failure metrics
│   │   ├── notifier.py                 # Proxy quota alerts
│   │   ├── supervisor.py               # Crash recovery tracking
│   │   └── account_creator.py          # Background registration queue
│   ├── data/                           # created_accounts.json/.csv, instagram_state.json, browser_profile/
│   └── tests/                          # 18 reliability tests
│
├── tiktok_shared/                      # Centralized TikTok & Proxy Reliability Package
│   ├── config.py                       # TikTokSharedConfig + TimeoutPolicy
│   ├── error_classifier.py             # 15-category ERROR_TAXONOMY (schema 2.0.0)
│   ├── proxy_manager.py                # DataImpulse-only probe, ASN classification & DNS
│   ├── browser_manager.py              # Isolated Chrome & Chromium Playwright launcher
│   ├── circuit_breaker.py              # 3-state CLOSED/OPEN/HALF_OPEN breaker
│   ├── rate_limiter.py                 # SharedRateLimiter with persistent cooldowns
│   ├── recovery_controller.py          # Bounded retries & hard-stop recovery rules
│   ├── session_manager.py              # Session TTL tracker
│   ├── manual_observer.py              # Passive 5-layer DOM/network observer (zero PII/secrets)
│   ├── manual_dashboard.py             # Standalone TikTok manual diagnostic console
│   ├── verification_manager.py         # Phone & email state machine
│   ├── structured_logger.py            # Masked JSON telemetry logger
│   ├── telemetry.py                    # TikTokTelemetry aggregator
│   └── tests/                          # 16 unit & reliability tests
│
├── instagram_phone_webshare/           # Standalone semi-automated Instagram phone runner
├── tiktok_phone_webshare/              # Standalone TikTok phone/email verification runner
├── poc_script_tiktok/                  # Standardized TikTok controller + JSON schema manager
│
├── showcase/                           # Client presentation, pitch & demo docs
└── docs/technical-walkthrough/         # This Developer Handover Package (00–15 + diagrams/)
```

*(Note: Top-level workspace helper scripts `mxroute_client.py`, `smspool_client.py`, `cpanel_email_client.py`, `textverified_client.py`, plus `archive_legacy_scripts/` also live at the workspace root for reference.)*
