# Kestrel Instagram Suite — Standalone, Reproducible & Persistent Application

A self-contained, reproducible, persistent automation and manual control suite for Instagram. Completely independent from external automation tasks or bot suites.

---

## 1. Requirements

Before installation, ensure your host environment meets the minimum requirements:

- **Operating System**: macOS (11+), Linux (Ubuntu 20.04+, Debian 11+, CentOS/RHEL 8+), or Windows 10/11 (64-bit).
- **Python**: Version 3.9 or higher (Python 3.9, 3.10, 3.11, 3.12, 3.13, 3.14 supported).
- **System Memory**: Minimum 2 GB RAM (4 GB recommended for browser automation).
- **Disk Space**: ~1.5 GB free disk space (includes isolated virtual environment and Playwright Chromium browser binaries).
- **Network & Ports**: Port `5050` (or custom port via `INSTAGRAM_PORT` environment variable) open locally. Outbound HTTPS (TCP port 443) connectivity.

---

## 2. Installation

The installation procedure is fully automated and idempotent. It creates an isolated virtual environment (`.venv/`), installs all Python dependencies, fetches Playwright Chromium binaries, registers OS-level background persistence, and performs self-validation diagnostics.

### macOS & Linux
Open your terminal in the application directory and run:
```bash
./install-instagram
```
*(Or alternatively: `bash install-instagram.sh`)*

### Windows
Open Command Prompt (`cmd.exe`) or PowerShell in the application directory and run:
```cmd
install-instagram.bat
```

The installer will execute 10 automated steps:
1. Detect Operating System and CPU architecture (x86_64, arm64).
2. Validate Python 3.9+ runtime availability.
3. Create required persistent directory trees (`data/`, `logs/`, `runtime/`, `config/`).
4. Generate safe default configuration `.env` from template if missing (preserving existing `.env`).
5. Bootstrap isolated virtual environment (`.venv/`).
6. Upgrade pip and install all Python dependencies from `requirements.txt`.
7. Download and cache Playwright Chromium browser binaries.
8. Register OS-level persistent background service:
   - **macOS**: `launchd` User Agent (`~/Library/LaunchAgents/com.kestrel.igsuite.plist`)
   - **Linux**: `systemd` User Service (`~/.config/systemd/user/instagram.service`)
   - **Windows**: Background Startup Runner (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\KestrelIGSuite.vbs`)
9. Create local executable CLI wrappers (`./instagram`, `./start-instagram`, `instagram.bat`, `start-instagram.bat`).
10. Execute the diagnostic verification suite (`instagram doctor`).

---

## 3. First Startup

Once installed, launch the application with a single command:

### macOS / Linux:
```bash
./start-instagram
```

### Windows:
```cmd
start-instagram.bat
```

Once started, the CLI will display:
```
INSTAGRAM SYSTEM ONLINE (PID: 12345) | Dashboard: http://127.0.0.1:5050
```

Open your browser and navigate to:
**[http://127.0.0.1:5050](http://127.0.0.1:5050)**

The unified web dashboard displays:
- Real-time Service Status & PID
- System Telemetry & Uptime
- Persistent Safety Gate Status (`LOW RISK`, `CAUTION`, `STOP`)
- Network & Proxy Status
- Browser Profile Manager with one-click `[Open Browser]` manual mode
- Live Sanitized Application Logs

---

## 4. Configuration

All configuration is managed through the `.env` file in the application root directory. Default template (see `.env.example` for complete list):

```env
# Kestrel Instagram Suite Configuration
INSTAGRAM_HOST=127.0.0.1
INSTAGRAM_PORT=5050
INSTAGRAM_LOG_LEVEL=INFO

# Network & Residential Proxy Settings (DataImpulse is the sole supported proxy provider)
INSTAGRAM_PROXY_REQUIRED=true
INSTAGRAM_PROXY=http://user:pass@gw.dataimpulse.com:823
INSTAGRAM_PROXY_STICKY=true
INSTAGRAM_PROXY_COUNTRY=us
PROXY_CONNECT_TIMEOUT_SEC=8
PROXY_MAX_RETRIES=2

# Browser Lifecycle & Performance
INSTAGRAM_BROWSER_PROFILE=data/browser_profile
BROWSER_HEADLESS=false
BROWSER_NAVIGATION_TIMEOUT_MS=45000
BROWSER_REUSE_ENABLED=true
BROWSER_CONTEXT_TTL_SEC=1800

# Rate Limiting & Circuit Breaker
RATE_LIMIT_MAX_CONCURRENCY=4
RATE_LIMIT_RETRY_MAX=3
RATE_LIMIT_BASE_BACKOFF_SEC=1.0
RATE_LIMIT_MAX_BACKOFF_SEC=30.0
RATE_LIMIT_CIRCUIT_THRESHOLD=5
RATE_LIMIT_CIRCUIT_RESET_SEC=30.0
RATE_LIMIT_ACCOUNT_PER_MIN=30
RATE_LIMIT_ENDPOINT_PER_MIN=60
RATE_LIMIT_CACHE_TTL_SEC=15.0
```

### Configuration Options
| Variable | Default | Description |
|---|---|---|
| `INSTAGRAM_HOST` | `127.0.0.1` | Local IP interface binding. |
| `INSTAGRAM_PORT` | `5050` | HTTP port for web dashboard and REST API. |
| `INSTAGRAM_LOG_LEVEL` | `INFO` | Logging severity (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `INSTAGRAM_PROXY_REQUIRED` | `false` | When `true`, stops service if no proxy is configured or valid. |
| `INSTAGRAM_PROXY` | *(empty)* | Optional proxy URI: `http://user:pass@host:port` or `socks5://user:pass@host:port`. |
| `INSTAGRAM_PROXY_STICKY` | `true` | Enables sticky per-session proxy pinning when supported by gateway. |
| `INSTAGRAM_PROXY_COUNTRY` | `us` | Country routing hint for gateway credentials. |
| `PROXY_CONNECT_TIMEOUT_SEC` | `8` | Connect timeout in seconds for proxy health/connectivity probes (2-60s). |
| `PROXY_MAX_RETRIES` | `2` | Bounded retry attempts for transient proxy health check errors (0-5). |
| `INSTAGRAM_BROWSER_PROFILE` | `data/browser_profile` | Directory housing persistent browser cookies, local storage, and session tokens. |
| `BROWSER_HEADLESS` | `false` | Runs automated browser sessions in headless mode when `true`. |
| `BROWSER_NAVIGATION_TIMEOUT_MS` | `45000` | Playwright page navigation timeout in milliseconds (5000-120000). |
| `BROWSER_REUSE_ENABLED` | `true` | Reuses live browser instances across isolated contexts to avoid redundant launches. |
| `BROWSER_CONTEXT_TTL_SEC` | `1800` | Maximum browser pool lifetime in seconds before clean rollover. |
| `RATE_LIMIT_MAX_CONCURRENCY` | `4` | Maximum concurrent outbound API calls through `RateLimitMiddleware`. |
| `RATE_LIMIT_RETRY_MAX` | `3` | Maximum retry attempts on HTTP `429`, `503`, and transient `5xx` responses. |
| `RATE_LIMIT_BASE_BACKOFF_SEC` | `1.0` | Initial delay for exponential backoff + full jitter (seconds). |
| `RATE_LIMIT_MAX_BACKOFF_SEC` | `30.0` | Maximum backoff delay cap in seconds. |
| `RATE_LIMIT_CIRCUIT_THRESHOLD` | `5` | Consecutive endpoint failures before tripping circuit breaker to `OPEN`. |
| `RATE_LIMIT_CIRCUIT_RESET_SEC` | `30.0` | Cooldown before an `OPEN` circuit transitions to `HALF_OPEN` probe. |
| `RATE_LIMIT_ACCOUNT_PER_MIN` | `30` | Sliding-window per-account request quota per 60 seconds. |
| `RATE_LIMIT_ENDPOINT_PER_MIN` | `60` | Sliding-window per-endpoint request quota per 60 seconds. |
| `RATE_LIMIT_CACHE_TTL_SEC` | `15.0` | Default TTL in seconds for read-only metadata response caching. |

### Observability & Diagnostic Endpoints
- `GET /api/metrics`: Returns real-time centralized telemetry counters (requests, latency, HTTP `403`/`429`/`5xx`, retries, proxy failures, browser init failures, session expirations) alongside live rate-limiter quotas and circuit-breaker states.
- `GET /api/proxy/diagnostics`: Runs structured DNS + proxy connectivity + IP health diagnostics.
- `./instagram metrics`: Prints the centralized telemetry summary and proxy diagnostics to stdout.

*Note: Any modifications to `.env` require a service restart (`./instagram restart`).*

---

## 5. Starting the Application

You can start the background service at any time:

```bash
# Unix (macOS / Linux):
./start-instagram
# or:
./instagram start

# Windows:
start-instagram.bat
# or:
instagram.bat start
```

The startup routine prevents duplicate instances, validates port availability, launches the background process supervisor, and verifies application health before reporting success.

---

## 6. Stopping the Application

To shut down the service cleanly:

```bash
# Unix (macOS / Linux):
./instagram stop

# Windows:
instagram.bat stop
```

Stopping performs a graceful termination (`SIGTERM`) of the backend server and supervisor, safely flushing persistent JSON state and closing any open browser instances.

---

## 7. Restarting the Application

To perform a clean restart:

```bash
# Unix (macOS / Linux):
./instagram restart

# Windows:
instagram.bat restart
```

---

## 8. Checking Status

To inspect the real-time operational status, PID, port, and Safety Gate:

```bash
# Unix (macOS / Linux):
./instagram status

# Windows:
instagram.bat status
```

Example status output:
```
=================================================================
  INSTAGRAM SYSTEM STATUS
=================================================================
  Service Status:        RUNNING (PID: 67123)
  Dashboard URL:         http://127.0.0.1:5050
  Health Check URL:      http://127.0.0.1:5050/health
  Safety Gate:           LOW RISK (Score: 95/100)
  Operating System:      Darwin 24.1.0 (arm64)
  Recent Errors:         0
  Consecutive Crashes:   0
=================================================================
```

---

## 9. Viewing Logs

The application rotates logs up to 5 MB with 3 backups, automatically sanitizing sensitive data (passwords, tokens, API keys, OTPs, and auth headers).

To view recent logs from the command line:

```bash
# View general application logs (default last 40 lines):
./instagram logs

# View error logs:
./instagram logs --type error

# View safety telemetry logs:
./instagram logs --type safety

# Specify number of lines:
./instagram logs --lines 100
```

Log files are located in `logs/`:
- `logs/application.log` — General operational logs.
- `logs/error.log` — Error stack traces and crash events.
- `logs/safety.log` — Safety Gate evaluations and threshold triggers.
- `logs/installation.log` — Detailed bootstrap installer history.

---

## 10. Running Diagnostics (`instagram doctor`)

To run the automated 9-point diagnostic validation suite:

```bash
# Unix (macOS / Linux):
./instagram doctor

# Windows:
instagram.bat doctor
```

Diagnostic checks performed:
1. **Operating System & Architecture**: Verifies platform compatibility.
2. **Python Runtime & Version**: Verifies Python 3.9+ environment.
3. **Persistent File Structure**: Verifies `data/`, `logs/`, `runtime/`, `config/`.
4. **Environment Configuration**: Validates `.env` and checks port conflicts.
5. **Virtual Environment**: Verifies isolated `.venv` binary presence.
6. **Required Python Packages**: Validates Flask, Playwright, python-dotenv, requests, pandas, openpyxl.
7. **Browser Engine / Playwright**: Verifies browser binary availability.
8. **Network & Proxy Subsystem**: Tests egress connectivity and proxy validity.
9. **Active Service Vitality**: Queries `/health` endpoint and tests PID state.

---

## 11. Updating

To update the application codebase without losing state or configurations:

1. Stop the running service:
   ```bash
   ./instagram stop
   ```
2. Pull or extract updated files into the directory.
3. Run the installer to update dependencies and refresh services idempotently:
   ```bash
   ./install-instagram
   ```
4. Start the service:
   ```bash
   ./start-instagram
   ```

*Your `data/`, `.env`, and `logs/` directories will remain untouched.*

---

## 12. Uninstalling

To uninstall the application cleanly and safely:

```bash
# Unix (macOS / Linux):
./uninstall-instagram

# Windows:
uninstall-instagram.bat
```

The uninstaller provides an interactive, non-destructive menu:
- Stops the running service and removes OS persistence (`launchd`, `systemd`, Windows Startup).
- Removes the virtual environment (`.venv/`) and cache directories.
- Prompts before removing `.env`, logs, or user session data.

---

## 13. Troubleshooting

### Port 5050 Already in Use
If port 5050 is occupied by another local service:
1. Edit `.env` and set a different port, e.g., `INSTAGRAM_PORT=5052`.
2. Restart the application: `./instagram restart`.

### Playwright Browser Not Launching
If Chromium fails to launch:
1. Run `./install-instagram` to re-fetch Playwright browser binaries.
2. Ensure required OS graphics libraries are present:
   - On Ubuntu/Debian: `sudo .venv/bin/playwright install-deps`
   - On Windows/macOS: No additional OS packages required.

### Service Fails to Start or Crashes in a Loop
The built-in process supervisor features crash-loop prevention:
- If the application crashes 3 times consecutively, it automatically halts restarts:
  `WARNING: Instagram service repeatedly failed. Check logs before attempting further restarts.`
- Check `logs/error.log` for the exact Python traceback.
- Once resolved, reset consecutive crashes by running: `./instagram start`.

### Proxy Connectivity Errors
If you see `NETWORK CONFIGURATION ERROR` on the dashboard:
- Verify your proxy credentials and host/port in `.env`.
- If no proxy is required, set `INSTAGRAM_PROXY_REQUIRED=false` in `.env`.

---

## 14. Supported Operating Systems

| OS | Supported Architecture | Service Manager | Browser Automation |
|---|---|---|---|
| **macOS 11+** (Big Sur to Sequoia) | Apple Silicon (arm64), Intel (x86_64) | `launchd` User Agent | Playwright Chromium |
| **Linux** (Ubuntu 20+, Debian 11+, RHEL 8+) | x86_64, aarch64 | `systemd` User Service | Playwright Chromium |
| **Windows 10 / 11** | x86_64 | Windows Startup Runner / VBS | Playwright Chromium |

---

## Compliance & Disclaimer
This suite does not implement fingerprint spoofing, device-ID spoofing, CAPTCHA bypass, security-challenge bypass, or proxy/fingerprint manipulation intended to evade Instagram enforcement.

The Safety Gate evaluates observable operational telemetry (error rates, crash history, proxy latency). Safety classifications are operational indicators and do not guarantee immunity from platform policy enforcement.
