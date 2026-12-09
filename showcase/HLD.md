# High-Level Architecture (HLD)

See diagram: [01_high_level_architecture.md](diagrams/01_high_level_architecture.md).

---

## Component-by-Component HLD Analysis

### 1. Single-Page Operator Interface (`unified_suite/templates/index.html`, `static/`)
- **What it does**: Renders an accessible 4-tab console (`Overview & Registry`, `YouTube Suite`, `Instagram Suite`, `TikTok Diagnostics`) plus a real-time EventSource SSE log feed.
- **Why it exists**: Replaces jumping across `127.0.0.1:5050`, `127.0.0.1:5055`, and terminal runners with one cohesive browser screen.
- **Communication**: Calls REST endpoints on `:5080` (`fetch`) and listens to `/api/events` (`EventSource`).
- **If it fails**: Backend subsystems continue running cleanly; the UI shows `"Reconnecting..."` in the status header and retries on the 6s polling loop.
- **Contribution**: Provides non-technical stakeholders and operators instant control and observability.

### 2. Unified Control Server (`unified_suite/app.py` & `orchestrator.py`)
- **What it does**: Exposes REST/SSE routes on `127.0.0.1:5080`, initializes `SuiteCoordinator`, loads workspace `.env` defaults cleanly, and routes requests to adapters.
- **Why it exists**: Centralizes orchestration, SSE telemetry broadcasting, and uniform JSON contracts.
- **Communication**: Direct Python method calls to `YouTubeAdapter`, `InstagramAdapter`, `TikTokAdapter`, and `proxy_bridge.py`.
- **If it fails**: Standalone daemons (`ig_ops_suite/server.py` on `:5050` and `yt_watch_engine/app.py` on `:5055`) remain unaffected.
- **Contribution**: Single unified lifecycle and health check (`/health`, `/api/overview`).

### 3. Platform Adapters (`unified_suite/adapters/*.py`)
- **What it does**: Abstracts subsystem-specific APIs (YouTube campaign runner, Instagram Safety Gate + Browser Manager + MXroute client, TikTok shared diagnostics + taxonomy) into unified Python dicts.
- **Why it exists**: Decouples the web UI from file paths, CSV formats, and namespace collisions across the three subprojects.
- **Communication**: `YouTubeAdapter` bridges to `:5055` via HTTP if running or loads `yt_watch_engine` asynchronously; `InstagramAdapter` calls `ig_ops_suite.core`; `TikTokAdapter` reads `tiktok_shared` & redacted account files.
- **If it fails**: Adapter exceptions surface sanitized error messages to callers and push `error` events to SSE without crashing other tabs.
- **Contribution**: Clean extensibility if future platforms or adapters are added.

### 4. DataImpulse Proxy & Redaction Bridge (`unified_suite/proxy_bridge.py`)
- **What it does**: Validates DataImpulse proxy URLs, performs live IP egress checks, masks proxy credentials (`redact_proxy_url`), masks emails/phones (`mask_contact`), and strips secrets (`sanitize_account_record`).
- **Why it exists**: Guarantees consistent DataImpulse enforcement and prevents secrets or PII from reaching HTTP APIs.
- **Communication**: Called synchronously by `SuiteCoordinator` and all three adapters.
- **If it fails**: Rejects malformed or unsupported providers (`400`/`502` JSON) with actionable diagnostics (e.g., HTTP `407` quota guidance).
- **Contribution**: Enforces workspace security and compliance posture in one shared gate.
