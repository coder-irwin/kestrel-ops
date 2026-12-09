# 02 — System Architecture

See diagrams:
- [01_system_architecture.md](diagrams/01_system_architecture.md)
- [02_runtime_ports_topology.md](diagrams/02_runtime_ports_topology.md)

---

## Architectural Layers

### 1. Presentation Layer (`unified_suite/templates/` & `unified_suite/static/`)
Built with standard HTML5, CSS custom properties (`color-scheme: dark`), and vanilla JavaScript—zero frontend build step or Node.js runtime required:
- **Accessible 4-Tab Workspace**: Uses WAI-ARIA `role="tablist"`, `role="tab"`, and `role="tabpanel"` with initial HTML `hidden` attributes on inactive panels, arrow-key navigation, and an underline border indicator (`::after` `border-block-end`) tied to `aria-selected="true"`.
- **Safe DOM Updates**: All API data renders exclusively via `textContent` and `document.createElement` to avoid DOM XSS injection.
- **Dual Transport**: REST JSON requests (`fetch`) for user actions + `EventSource('/api/events')` for continuous server-push logs.

### 2. Control Plane API & Coordinator (`unified_suite/app.py`, `orchestrator.py`)
- **`app.py`** initializes Flask on `127.0.0.1:5080` (configurable via `UNIFIED_HOST`/`UNIFIED_PORT`), lazily instantiates a singleton `SuiteCoordinator`, and routes requests across 13 endpoints.
- **`SuiteCoordinator`** holds:
  - A bounded `queue.Queue(maxsize=1000)` acting as a cross-platform SSE event bus (dropping oldest items gracefully if full so worker threads never stall).
  - Three isolated adapters (`YouTubeAdapter`, `InstagramAdapter`, `TikTokAdapter`).
  - Workspace `.env` loader (`_load_workspace_env()`) checking workspace root, `ig_ops_suite/.env`, and `yt_watch_engine/.env` with `os.environ.setdefault()` precedence.

### 3. Platform Adapter Layer & Coexistence Design (`unified_suite/adapters/`)
Because three independent projects shared module names (`config.py`, `proxy_manager.py`, `telemetry.py`, `rate_limiter.py`, `browser_manager.py`), adapters enforce strict import isolation:
- **`InstagramAdapter`** places `ig_ops_suite/` on `sys.path` and imports cleanly from the `core.*` package namespace (`core.safety_gate`, `core.browser_manager`, `core.network`, etc.).
- **`TikTokAdapter`** imports explicitly from the `tiktok_shared.*` package namespace while reading passive diagnostic and HAR snapshots captured by `core.browser_manager`.
- **`YouTubeAdapter`** checks `http://127.0.0.1:5055/api/status` (`0.6s` timeout). If the standalone YouTube daemon is already running, campaign start/stop calls delegate over HTTP cleanly without fighting port `5055` or splitting state. Otherwise, it imports `yt_watch_engine` asynchronously inside an isolated worker thread.

### 4. Security, Redaction & Proxy Enforcement (`unified_suite/proxy_bridge.py`)
Every proxy test and account registry response passes through a single audit boundary:
- **Provider Gate**: `validate_dataimpulse_proxy()` accepts only `*.dataimpulse.com` hosts.
- **Credential Masking**: `redact_proxy_url()` converts `http://user123456:secret@gw.dataimpulse.com:823` into `http://user***@gw.dataimpulse.com:823`.
- **PII / Secret Scrubbing**: `sanitize_account_record()` strips `password`, `email_password`, `otp`, and session cookies while masking emails (`al***r@example.com`) and phones (`***0101`).

### 5. Storage & Persistence Topology
The workspace uses **lightweight file-based persistence**—zero external database server (Postgres/MySQL/Redis) is required to run:
- `yt_watch_engine/results/view_sessions_log.csv` + `session_summary.json`
- `ig_ops_suite/data/instagram_state.json`, `created_accounts.json`, `created_accounts.csv`, and `data/browser_profile/<browser>/`
- `instagram_phone_webshare/data/instagram_phone_accounts.json`
- `tiktok_phone_webshare/data/tiktok_phone_accounts.json`
- `poc_script_tiktok/data/tiktok_accounts_record.json`
- Rotating log files inside `ig_ops_suite/logs/` and `tiktok_shared/logs/`
