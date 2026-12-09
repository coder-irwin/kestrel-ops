# 13 — Maintenance & Engineering Handover Guide

---

## Routine Operational Checks

1. **Daily / Weekly**:
   - Inspect DataImpulse residential IP probe latency (`POST /api/proxy/probe`) and quota health.
   - Review `yt_watch_engine/results/session_summary.json` success rate and average watch duration.
   - Rotate / archive large log files inside `ig_ops_suite/logs/` and `tiktok_shared/logs/` if disk usage grows.
2. **Dependency Upgrades**:
   - Pin tested versions cleanly inside root `requirements.txt`. After updating `playwright`, always run `.venv/bin/python -m playwright install chromium` and run all test suites below.

---

## Pre-Release Verification Suite

Before shipping any change across adapters or subsystems, run all three regression suites:

```bash
cd kestrel-ops
.venv/bin/python -m py_compile unified_suite/*.py unified_suite/adapters/*.py unified_suite/tests/*.py
.venv/bin/python -m unittest discover -s unified_suite/tests -v
.venv/bin/python -m unittest discover -s ig_ops_suite/tests -q
.venv/bin/python -m unittest discover -s tiktok_shared/tests -q
```

---

## Known Technical Debt Worth Addressing Over Time

1. **Module Name Deduplication**: Consolidate overlapping top-level module filenames (`config.py`, `proxy_manager.py`, `rate_limiter.py`, `telemetry.py`) inside `yt_watch_engine` under explicit package imports to simplify cross-module testing.
2. **WSGI + Persistent Event Bus**: Move in-memory `event_queue` inside `SuiteCoordinator` to Redis Pub/Sub before running multi-worker Gunicorn/Waitress processes.
3. **Web Authentication**: Add Basic Auth/SSO middleware before deploying outside `127.0.0.1`.
