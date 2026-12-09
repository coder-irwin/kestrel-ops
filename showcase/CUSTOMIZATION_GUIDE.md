# Customization & Production Hardening Guide

---

## 1. Adding a New Platform Tab or Workflow Adapter
1. Create `unified_suite/adapters/<platform>_adapter.py` exposing `get_status()` and action methods emitting events via `emit_event(platform, level, title, message)`.
2. Instantiate it inside `SuiteCoordinator.__init__` (`unified_suite/orchestrator.py`).
3. Register REST routes in `unified_suite/app.py` and add a corresponding `role="tab"` button + `role="tabpanel"` section inside `unified_suite/templates/index.html` (handled automatically by the existing tab keyboard/selection script in `static/app.js`).

## 2. Hardening Before Remote / Team Exposure
1. **Authentication & HTTPS**: Bind behind Nginx/Caddy + HTTPS with HTTP Basic Auth, JWT, or OAuth; `127.0.0.1:5080` currently assumes localhost operator access.
2. **WSGI Server**: Run `gunicorn` / `waitress` with multi-worker support if deploying remotely (moving SSE queue/state into Redis Pub/Sub so workers share events).
3. **Database Persistence**: Migrate CSV (`yt_watch_engine/results/view_sessions_log.csv`) and JSON records into SQLite/PostgreSQL if concurrent write throughput grows.
4. **Module Conflict Cleanup**: Long-term, rename top-level helper modules (`config.py`, `telemetry.py`, `proxy_manager.py`) inside `yt_watch_engine/` under a proper package namespace so every adapter imports cleanly without `sys.path` ordering considerations.
