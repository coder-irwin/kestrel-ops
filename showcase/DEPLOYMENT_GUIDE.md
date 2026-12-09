# Deployment & Operations Guide

---

## Port Architecture & Coexistence

| Component | Default Port | Role |
|---|---|---|
| **Kestrel Ops Unified Suite (`unified_suite/app.py`)** | `5080` | **Single Unified Interface** (Overview, YouTube, Instagram, TikTok, SSE, Accounts) |
| Standalone Instagram/TikTok Server (`ig_ops_suite/server.py`) | `5050` | Optional standalone backend (unchanged) |
| Standalone YouTube Bot (`yt_watch_engine/app.py`) | `5055` | Optional standalone backend (`Unified Suite` delegates to it automatically if running) |

Override unified host/port with `UNIFIED_HOST` and `UNIFIED_PORT`.

---

## Running Locally

```bash
cd kestrel-ops

# Recommended one-click launcher (uses .venv/bin/python)
./unified_suite/start_unified.sh

# Or direct Python invocation
.venv/bin/python unified_suite/app.py
```

On macOS, double-clicking [`START_UNIFIED_MAC.command`](../unified_suite/START_UNIFIED_MAC.command) starts the server cleanly.

---

## Verification Commands

```bash
# 1. Compile check across unified suite
.venv/bin/python -m py_compile unified_suite/*.py unified_suite/adapters/*.py unified_suite/tests/*.py

# 2. Run unified suite unit & API contract tests
.venv/bin/python -m unittest discover -s unified_suite/tests -v

# 3. Run shared TikTok reliability tests
.venv/bin/python -m unittest discover -s tiktok_shared/tests -q
```
