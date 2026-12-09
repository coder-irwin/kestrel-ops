# Release Candidate Checklist & Pinned Environment Matrix

> **Historical Note**: `tiktok_phone_webshare` is retained solely as a directory name for path compatibility; DataImpulse is the sole supported proxy provider across all packages.

## 1. Pinned Browser & Runtime Versions
| Component / Repo | Python | Playwright Pin | Playwright Chromium | Official Chrome |
|---|---|---|---|---|
| `tiktok_shared` | `3.14.5` | `playwright==1.64.1` | `156.0.8078.4` | `158.0.8127.89` |
| `tiktok_phone_webshare` | `3.14.5` | `playwright==1.64.1` | `156.0.8078.4` | `158.0.8127.89` |
| `poc_script_tiktok` | `3.14.5` | `playwright==1.64.1` | `156.0.8078.4` | `158.0.8127.89` |
| `ig_ops_suite` | `3.14.5` | `playwright==1.65.2` | `159.0.8154.6` | `158.0.8127.89` |

Additional pinned dependencies for `ig_ops_suite/requirements.txt`:
`flask==3.1.3`, `pandas==3.1.1`, `openpyxl==3.1.5`, `requests==2.34.2`, `python-dotenv==1.2.4`.

---

## 2. Release-Readiness Checklist
- [x] **Browser & Dependency Pins**: Pinned exact `playwright` versions in all 4 `requirements.txt` manifests; do not mix `.venv`s implicitly.
- [x] **Secret Exclusion in Release Bundle**: Removed `.env`, legacy `poll_otp.py`, and hardcoded credentials from `.env.example`, `app.py`, and `README.md`; verified `Kestrel Ops_Instagram_Suite.zip` contains 0 sensitive credentials/tokens.
- [x] **Standalone ZIP Verification**: Extracted `Kestrel Ops_Instagram_Suite.zip` to a clean temp folder, verified `py_compile`, `/health` (`200`), `/api/metrics` (`200`), `/api/browsers` (`200`), and full `unittest` pass (`17/17`).
- [x] **DataImpulse-Only Proxy Enforcement**: Zero active Webshare references; warm sticky latency baseline verified (`1068.1 - 1412.5 ms`, avg `1172.9 ms`, `5/5` sticky IP `198.34.96.62`).
- [x] **Mock Failure Recovery & Rate Limits**: Verified offline mocks for Chrome/Chromium init, DNS failure, HTTP 407, timeout, HTTP 429 (`Retry-After`), HTTP 403 halt, HTTP 503 backoff, duplicate blocking, and circuit breaker transitions.
- [x] **Instagram Regression Baseline**: Preserved and verified (`17/17` tests + `./instagram doctor` `READY` + `./instagram status` `PID: 11262`).
- [ ] **Outstanding Live Manual TikTok Baseline**: Once the 24h TikTok restriction clears, execute **one** clean manual signup attempt (without automated retries or proxy rotation) to log the live `/passport/` HTTP status and application `error_code`.
