# Kestrel Ops

**A unified cross-platform local control plane (`http://127.0.0.1:5080`) integrating YouTube 144p view telemetry, Instagram Safety Gate and account tooling, and TikTok diagnostic orchestration behind a DataImpulse sticky residential proxy layer.**

---

## Key Capabilities

| Module / Surface | Capabilities | Primary Modules |
|---|---|---|
| **Unified Control Plane (`:5080`)** | 4-tab web dashboard (Overview, YouTube, Instagram, TikTok), live Server-Sent Events (`/api/events`), unified redacted account registry (`/api/accounts`), Playwright browser launcher, and DataImpulse probe | `unified_suite/app.py`, `unified_suite/orchestrator.py`, `unified_suite/proxy_bridge.py` |
| **YouTube Suite (`:5055` / Embedded)** | Configurable watch campaigns (`target_url`, concurrency `1-20`, watch range, playback speed, forced `144p` low-bandwidth mode), real-time progress, bandwidth savings estimator, and CSV/JSON export | `unified_suite/adapters/youtube_adapter.py`, `yt_watch_engine/` |
| **Instagram Suite (`:5050` / Embedded)** | Persistent Safety Gate scoring (`LOW_RISK`, `CAUTION`, `STOP`), crash-safe supervisor, DataImpulse connectivity & quota alerts, isolated browser profile management, MXroute IMAP mailbox tester, and automated Email + IMAP OTP Instagram account creation with human checkpoint resume | `unified_suite/adapters/instagram_adapter.py`, `ig_ops_suite/` |
| **TikTok Diagnostics & Core (`2.0.0`)** | 15-category error classifier, deterministic 13-state verification state machine, 5-layer passive `/passport/` diagnostic observer, sliding-window rate limiter, circuit breaker, and redacted HAR telemetry | `unified_suite/adapters/tiktok_adapter.py`, `tiktok_shared/`, `tiktok_phone_webshare/`, `poc_script_tiktok/` |

---

## Architecture Overview

```mermaid
flowchart LR
    UI["Unified Web UI (:5080)\nOverview | YouTube | Instagram | TikTok"] --> API["unified_suite/app.py\nFlask REST API + SSE (/api/events)"]
    API --> COORD["SuiteCoordinator\n(unified_suite/orchestrator.py)"]
    COORD --> YT["YouTubeAdapter\n(:5055 Daemon Bridge or In-Process)"]
    COORD --> IG["InstagramAdapter\n(Safety Gate, Browser, MXroute IMAP)"]
    COORD --> TT["TikTokAdapter\n(Diagnostics, 15-Class Taxonomy, Rate Limits)"]
    COORD --> PRX["DataImpulse Proxy & Redaction Bridge\n(Sticky Sessions, Zero Secrets in Logs/UI)"]
```

Additional architectural breakdowns and sequence diagrams are available in:
- [`showcase/ARCHITECTURE.md`](showcase/ARCHITECTURE.md) and [`showcase/diagrams/`](showcase/diagrams/)
- [`docs/technical-walkthrough/02_SYSTEM_ARCHITECTURE.md`](docs/technical-walkthrough/02_SYSTEM_ARCHITECTURE.md)

---

## Video Walkthrough (Setup and Working Demo)

- Complete Setup & Live Working Walkthrough (H.264 MP4, 1280x720): [`showcase/KESTREL_OPS_SETUP_AND_WALKTHROUGH.mp4`](showcase/KESTREL_OPS_SETUP_AND_WALKTHROUGH.mp4)

---

## Easy Setup: Windows, macOS, and Linux

### Prerequisites
- **Python 3.10 or newer** (Windows installer: check **Add Python to PATH**; macOS: `python.org` or `brew install python@3.12`)
- **Git** (`git clone`)
- **DataImpulse Residential Proxy account** (Host `gw.dataimpulse.com`, Port `823`, Username, Password)

### Option A: One-Click Automated Setup & Launch

1. **Clone the repository**:
   ```bash
   git clone https://github.com/coder-irwin/kestrel-ops.git
   cd kestrel-ops
   ```

2. **Configure `.env` (or let the launcher create it on first run)**:
   ```bash
   cp .env.example .env   # Windows CMD: copy .env.example .env
   ```
   Open `.env` and set your DataImpulse credentials:
   ```env
   PROXY_SERVER=http://gw.dataimpulse.com:823
   PROXY_USER=your_dataimpulse_username
   PROXY_PASS=your_dataimpulse_password
   PROXY_COUNTRY=us
   PROXY_STICKY_TTL_MIN=30
   ```
   See [`docs/PROXY_SETUP_GUIDE.md`](docs/PROXY_SETUP_GUIDE.md) for complete proxy configuration, sticky session flags, and troubleshooting.

3. **Run the platform launcher** (automatically creates `.venv`, installs `requirements.txt`, installs Playwright Chromium, creates `.env` if absent, opens the browser, and starts `:5080`):
   - **Windows**: Double-click `Setup_And_Run_Windows.bat` (or `unified_suite\Start_Windows.bat`), or run from Command Prompt / PowerShell:
     ```bat
     Setup_And_Run_Windows.bat
     ```
   - **macOS (Finder)**: Double-click `Setup_And_Run_Mac.command` (if macOS Gatekeeper prompts, right-click -> **Open** once).
   - **macOS / Linux (Terminal)**:
     ```bash
     ./setup_and_run.sh
     ```

4. Open **`http://127.0.0.1:5080`** in your browser.

---

### Option B: Manual Step-by-Step CLI Setup

**macOS / Linux:**
```bash
git clone https://github.com/coder-irwin/kestrel-ops.git
cd kestrel-ops

python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt
python -m playwright install chromium

cp .env.example .env
# Edit .env with your PROXY_USER and PROXY_PASS

python unified_suite/app.py
```

**Windows (PowerShell):**
```powershell
git clone https://github.com/coder-irwin/kestrel-ops.git
cd kestrel-ops

py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt
python -m playwright install chromium

copy .env.example .env
# Edit .env with your PROXY_USER and PROXY_PASS

python unified_suite\app.py
```

---

## Standalone Tool Entrypoints

All underlying suites remain usable independently alongside `:5080`:

| Component | Purpose | Launch Command |
|---|---|---|
| **Unified Control Plane (`:5080`)** | Single dashboard for all 3 suites | `.venv/bin/python unified_suite/app.py` |
| **YouTube Bot (`:5055`)** | Dedicated YT 144p view runner | `.venv/bin/python yt_watch_engine/app.py` |
| **Instagram Suite (`:5050`)** | Standalone IG server & Safety Gate | `.venv/bin/python ig_ops_suite/server.py` |
| **Instagram Phone Runner** | Interactive IG phone/SMS runner | `cd instagram_phone_webshare && python app.py` |
| **TikTok Phone/Email Runner** | Interactive TikTok runner with guardrails | `cd tiktok_phone_webshare && python app.py` |
| **TikTok Manual Dashboard** | Passive `/passport/` diagnostic UI | `.venv/bin/python tiktok_shared/manual_dashboard.py` |

---

## Unified Control Plane API Reference (`http://127.0.0.1:5080`)

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Renders the 4-tab Unified Control Plane web interface |
| `GET` | `/health` | Aggregated health status across YouTube, Instagram Safety Gate, and TikTok |
| `GET` | `/api/overview?refresh=true\|false` | Complete cross-platform status payload |
| `GET` | `/api/events` | Server-Sent Events (SSE) live telemetry stream |
| `POST` | `/api/proxy/probe` | Live DataImpulse egress check (`{"country":"us","proxy":"optional"}`) |
| `POST` | `/api/browser/open` | Launches clean Chrome/Chromium window with optional redacted HAR capture |
| `POST` | `/api/browser/close` | Terminates active managed browser session |
| `POST` | `/api/browser/clear` | Clears ephemeral browser profiles and resets error counters |
| `GET` | `/api/accounts?platform=all\|youtube\|instagram\|tiktok` | Sanitized multi-platform activity registry (zero secrets/PII) |
| `GET` | `/api/youtube/status` | YouTube engine status and bandwidth/watch summary |
| `POST` | `/api/youtube/campaign/start` | Starts a configured YouTube watch campaign |
| `POST` | `/api/youtube/campaign/stop` | Stops active YouTube watch campaign |
| `GET` | `/api/instagram/status` | Instagram Safety Gate, network, browser, and rate-limiter status |
| `POST` | `/api/instagram/safety-check` | Runs live proxy check and recomputes Safety Gate score |
| `POST` | `/api/instagram/test-mailbox` | Tests MXroute IMAP login connectivity |
| `GET` | `/api/instagram/account/randomize` | Generates randomized Instagram profile defaults (name, handle, password, birthday) |
| `GET` | `/api/instagram/account/status` | Queries active Instagram account creation task status |
| `POST` | `/api/instagram/account/create` | Starts automated Instagram Email + IMAP OTP registration flow via DataImpulse |
| `POST` | `/api/instagram/account/resume` | Signals manual verification checkpoint complete to resume registration |
| `GET` | `/api/tiktok/status` | TikTok diagnostic snapshot, cooldowns, and state machine status |
| `GET` | `/api/tiktok/taxonomy` | Returns the 15-category Error Classifier schema (`2.0.0`) |

---

## Repository Structure

```text
kestrel-ops/
├── Setup_And_Run_Mac.command       # One-click macOS setup & launch
├── Setup_And_Run_Windows.bat       # One-click Windows setup & launch
├── setup_and_run.sh                # One-click macOS/Linux CLI setup & launch
├── requirements.txt                # Shared Python dependencies
├── .env.example                    # Zero-secret environment template
├── .gitignore                      # Excludes .env, credentials, logs, .venv, artifacts
├── unified_suite/                  # Unified Control Plane (:5080)
│   ├── app.py                      # Flask server + REST/SSE endpoints
│   ├── orchestrator.py             # SuiteCoordinator & .env precedence loader
│   ├── proxy_bridge.py             # DataImpulse validation & PII/secret redaction
│   ├── adapters/                   # YouTube, Instagram, and TikTok adapters
│   ├── templates/ & static/        # Accessible 4-tab dark UI
│   ├── demo/                       # Demo recorder & H.264 walkthrough clips
│   └── tests/                      # Unified suite unit & API tests
├── yt_watch_engine/               # YouTube 144p view worker & tracker (:5055)
├── ig_ops_suite/      # Instagram Safety Gate, supervisor & IMAP tools (:5050)
├── tiktok_shared/                  # Shared TikTok proxy, state machine & classifier (2.0.0)
├── instagram_phone_webshare/       # Instagram phone verification CLI runner
├── tiktok_phone_webshare/          # TikTok phone/email verification runner
├── poc_script_tiktok/              # Standardized TikTok controller & JSON manager
├── docs/
│   ├── PROXY_SETUP_GUIDE.md        # DataImpulse setup & error troubleshooting guide
│   └── technical-walkthrough/      # 16-part developer handbook + architecture diagrams
└── showcase/                       # HLD/LLD, tool docs, testing report & walkthrough video
```

---

## Running Automated Tests

Run all verification suites from the repository root (`macOS/Linux`):

```bash
.venv/bin/python -m unittest discover -s unified_suite/tests -v
.venv/bin/python -m unittest discover -s ig_ops_suite/tests -v
.venv/bin/python -m unittest discover -s tiktok_shared/tests -v
.venv/bin/python -m unittest discover -s instagram_phone_webshare/tests -v
.venv/bin/python -m unittest discover -s tiktok_phone_webshare/tests -v
```

On Windows PowerShell, substitute `.venv\Scripts\python.exe` for `.venv/bin/python`.

---

## Documentation Index

- **Proxy Setup & Troubleshooting**: [`docs/PROXY_SETUP_GUIDE.md`](docs/PROXY_SETUP_GUIDE.md)
- **Complete Technical Walkthrough (00-15)**: [`docs/technical-walkthrough/`](docs/technical-walkthrough/00_PROJECT_INTRODUCTION.md)
- **Architecture & Sequence Diagrams**: [`showcase/ARCHITECTURE.md`](showcase/ARCHITECTURE.md)
- **Tool & API Documentation**: [`showcase/TOOL_DOCUMENTATION.md`](showcase/TOOL_DOCUMENTATION.md)
- **Live Demo & Presentation Guide**: [`showcase/LIVE_DEMO.md`](showcase/LIVE_DEMO.md)
- **Testing & Verification Report**: [`showcase/TESTING_REPORT.md`](showcase/TESTING_REPORT.md)
- **TikTok Anti-Abuse Investigation Report**: [`tiktok_phone_webshare/ROOT_CAUSE_AND_VERIFICATION_REPORT.md`](tiktok_phone_webshare/ROOT_CAUSE_AND_VERIFICATION_REPORT.md)

---

## Security and Operational Boundaries

- **No Secrets Committed**: `.env`, `team_credentials.csv`, proxy passwords, IMAP passwords, and runtime tokens are excluded via `.gitignore` and masked at runtime.
- **No Automated Risk-Engine Bypass**: When platforms enforce rate limits (`HTTP 429`, `Maximum number of attempts reached`) or CAPTCHAs, the system classifies the failure (`PLATFORM_ATTEMPT_LIMIT` / `CAPTCHA_REQUIRED`), trips cooldowns/circuit breakers, and hands off to manual browser verification rather than retrying or rotating IPs to evade enforcement.
