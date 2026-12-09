# 15 — Phase 10 Mandatory Verification Checklist

Every item below was verified directly against `kestrel-ops` and its live processes.

---

## Verified Setup, Tests & Live Services

| Verification Check | Verified Status | Exact Evidence Observed |
|---|---|---|
| Python version & `.venv` packages | Verified | `Python 3.14.5`; `Flask==3.1.3`, `playwright==1.64.1`, `pandas==3.1.1`, `openpyxl==3.1.5`, `requests==2.34.2`, `python-dotenv==1.2.4` |
| Root `requirements.txt` & `.env.example` | Verified | Clean dependency manifest + zero-secret template created; tested pip availability |
| Cross-platform launchers | Verified | `unified_suite/start_unified.sh` (executable), `START_UNIFIED_MAC.command` (executable), `Start_Windows.bat`; plus `yt_watch_engine/` and `ig_ops_suite/` OS scripts |
| Compilation check | Verified | `.venv/bin/python -m py_compile unified_suite/*.py unified_suite/adapters/*.py unified_suite/tests/*.py` -> exit `0` |
| Unified Suite tests (`8 tests`) | Passed | `Ran 8 tests in 8.841s — OK` (redaction, DataImpulse policy check, all status/taxonomy/accounts routes) |
| Instagram Suite tests (`18 tests`) | Passed | `Ran 18 tests in 14.382s — OK` |
| TikTok Shared tests (`16 tests`) | Passed | `Ran 16 tests in 20.783s — OK` |
| Live HTTP `GET /`, `/health`, `/api/*` on `:5080` | Passed | All 8 GET endpoints returned `200 OK` against live process |
| Live DataImpulse `POST /api/proxy/probe` | Passed | `200 OK` -> `exit_ip: 95.135.204.126`, `latency_ms: 707.7`, `sticky_session_id: 04e250de` |
| Live `POST /api/instagram/safety-check` | Passed | `200 OK` -> `LOW RISK` |
| Error-case HTTP `400` / `502` handling | Verified | Verified unsupported proxy (`Provider: Unsupported`) & initial HTTP `407` error payload before credential-precedence fix |
| Shutdown & clean restart (`task-3699` -> `task-3712`) | Verified | Cancelled live server and restarted cleanly on `127.0.0.1:5080` without orphaned port locks |

---

## Explicitly Scoped Limitations (Not Verified / Outside Current Build)

- **Clean fresh VM / Windows / Linux execution**: Verified live on macOS arm64; Windows `.bat` and Linux `systemd`/Nginx configs are provided as developer instructions and were not executed on separate VMs in this session.
- **Interactive UI Playwright launches over `:5080`**: Tested internally via `ig_ops_suite/tests` (`test_tiktok_integration.py` launching Chromium on test pages); not manually triggered via clicking UI buttons in a live user desktop browser.
- **Remote IMAP & SMSPool Paid Calls**: SMSPool tests executed cleanly against local mock HTTP servers (`HTTP 503` recovery); live paid SMS purchases and remote MXroute logins depend on user-supplied credentials.
