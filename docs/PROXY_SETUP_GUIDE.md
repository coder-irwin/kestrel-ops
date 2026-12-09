# DataImpulse Residential Proxy Setup and Troubleshooting Guide

This guide explains how to configure, verify, and troubleshoot residential proxy routing across the entire Kestrel Ops on Windows, macOS, and Linux.

---

## 1. Proxy Policy and Architecture

The Unified Control Plane (`unified_suite`) enforces **DataImpulse (`*.dataimpulse.com`)** as the sole supported residential proxy provider for unified probes and TikTok/Instagram browser sessions.

Key design guarantees:
- **Zero OS Environment Pollution**: Proxy URLs are parsed explicitly in code (`unified_suite/proxy_bridge.py`, `tiktok_shared/proxy_manager.py`, `ig_ops_suite/core/network.py`) rather than exporting global `HTTP_PROXY`/`HTTPS_PROXY` variables.
- **Automatic Sticky Session Pinning**: When `sessid.` is not present in the username, the platform injects a deterministic session ID and TTL (`__cr.<country>;sessid.<8hex>;sessttl.<minutes>`), keeping your browser exit IP consistent between initial page load and verification steps.
- **Credential Redaction**: Passwords, proxy URLs, OTPs, and session tokens are stripped or masked (`http://user***@gw.dataimpulse.com:823`) before reaching logs, telemetry, or the web UI.

---

## 2. Obtaining DataImpulse Credentials

1. Sign in to your DataImpulse dashboard: `https://app.dataimpulse.com/dashboard`.
2. Navigate to **Residential Proxies** -> **Proxy Generator** (or **Credentials**).
3. Copy your:
   - **Host / Gateway**: `gw.dataimpulse.com`
   - **Port**: `823`
   - **Username / Login**: e.g. `ab12cd34ef56`
   - **Password**: your residential sub-user password
4. Confirm you have active traffic balance (`GB` remaining) under your plan.

---

## 3. Single-File `.env` Configuration (Windows, macOS, Linux)

A single `.env` file at the repository root configures **all suites simultaneously**.

If you ran the one-click setup script (`Setup_And_Run_Mac.command` or `Setup_And_Run_Windows.bat`), `.env` was automatically created from `.env.example`. Otherwise copy it manually:

macOS / Linux:
```bash
cp .env.example .env
```

Windows (PowerShell / Command Prompt):
```bat
copy .env.example .env
```

Edit `.env` and fill in your DataImpulse credentials:

```env
# Unified Control Plane
UNIFIED_HOST=127.0.0.1
UNIFIED_PORT=5080

# DataImpulse Residential Proxy (Required for Proxy Probes, Instagram, and TikTok)
PROXY_SERVER=http://gw.dataimpulse.com:823
PROXY_USER=your_dataimpulse_username
PROXY_PASS=your_dataimpulse_password
PROXY_COUNTRY=us
PROXY_STICKY_TTL_MIN=30
```

### Supported Credential Formats
The orchestrator resolves credentials in the following order:
1. Custom proxy string submitted in the Dashboard UI (`Probe DataImpulse` input field), supporting either:
   - Standard URL: `http://USER:PASS@gw.dataimpulse.com:823`
   - Colon format: `gw.dataimpulse.com:823:USER:PASS`
2. Explicit override variables (`INSTAGRAM_PROXY`, `DEFAULT_PROXY`, `PROXY_GATEWAY`)
3. Composed fields from `.env` (`PROXY_SERVER` + `PROXY_USER` + `PROXY_PASS`, or `PROXY_HOST` + `PROXY_PORT` + `PROXY_USER` + `PROXY_PASS`)

### Country Targeting & Sticky Session Parameters
- `PROXY_COUNTRY=us`: Appends `__cr.us` to the DataImpulse username when `__cr.` is omitted. Common codes: `us`, `gb`, `ca`, `de`, `fr`, `in`.
- `PROXY_STICKY_TTL_MIN=30`: Sets `;sessttl.30` (range `1` to `120` minutes) in `tiktok_shared` so one browser context retains the same residential exit IP.
- If you pass a pre-formatted DataImpulse username such as `myuser__cr.us;sessid.a1b2c3d4`, existing flags are preserved without double-appending.

---

## 4. Per-Suite Proxy Behavior

### A. Unified Overview Probe (`http://127.0.0.1:5080`)
- Click **Probe DataImpulse** in the Overview tab, or call:
  ```bash
  curl -X POST http://127.0.0.1:5080/api/proxy/probe \
    -H "Content-Type: application/json" \
    -d '{"country":"us"}'
  ```
- Expected success response (`200 OK`):
  ```json
  {
    "connected": true,
    "provider": "DataImpulse",
    "status": "online",
    "exit_ip": "79.176.41.148",
    "sticky_session_id": "e9e4ea64",
    "latency_ms": 1135.2,
    "proxy_masked": "http://gw.dataimpulse.com:823"
  }
  ```

### B. Instagram Suite (`ig_ops_suite` / Instagram Tab)
- Reads `INSTAGRAM_PROXY` if set; otherwise automatically composes the proxy URL from root `PROXY_SERVER` + `PROXY_USER` + `PROXY_PASS`.
- Set `INSTAGRAM_PROXY_REQUIRED=true` in `.env` if you want the Safety Gate to drop to `STOP` whenever the proxy is offline or unconfigured.
- Leave `INSTAGRAM_PROXY_REQUIRED=false` if you want local direct-network UI inspection without blocking `/health`.

### C. TikTok Diagnostics & Runners (`tiktok_shared`, `tiktok_phone_webshare`, `poc_script_tiktok`)
- Reads `PROXY_SERVER`, `PROXY_USER`, `PROXY_PASS`, `PROXY_COUNTRY`, and `PROXY_STICKY_TTL_MIN` from `.env`.
- Runs DNS resolution pre-flight (`socket.getaddrinfo`) and IP reputation checks (`ipinfo.io` ASN classification) before browser navigation.
- Aligns browser `timezone_id` and `locale` (e.g. `America/New_York` / `en-US` for `PROXY_COUNTRY=us`) to match the residential exit node.

### D. YouTube Bot (`yt_watch_engine`)
- Supports rotating residential gateways or line-by-line proxies in `yt_watch_engine/proxies.txt` (`http://user:pass@gw.dataimpulse.com:823`).
- Leave `proxies.txt` empty (comments only) for direct playback testing.

---

## 5. Verification Checklist

Run these checks after editing `.env`:

1. **Automated Unit Verification**:
   - macOS / Linux: `.venv/bin/python -m unittest discover -s unified_suite/tests -v`
   - Windows: `.venv\Scripts\python.exe -m unittest discover -s unified_suite\tests -v`
2. **Live Proxy Probe**:
   - Start the suite and open `http://127.0.0.1:5080`.
   - Click **Probe DataImpulse** and confirm `status: online` and a residential `exit_ip`.
3. **Instagram Safety Check**:
   - Open the **Instagram Suite** tab and click **Run Safety Gate Check**. Confirm `LOW RISK` and `Proxy Verified`.

---

## 6. Troubleshooting Reference

| Error / Symptom | Category | Root Cause | Resolution |
|---|---|---|---|
| `HTTP 407 Proxy Authentication Required` | `AUTH_FAILED` | Incorrect `PROXY_USER` / `PROXY_PASS`, wrong sub-user credentials, or wrong username suffix syntax | Re-copy login and password from DataImpulse Proxy Generator; verify no extra quotes or spaces in `.env`. |
| `HTTP 407` with traffic message or `HTTP 402` | `TRAFFIC_EXHAUSTED` / `402_QUOTA_EXHAUSTED` | DataImpulse residential bandwidth balance is `0 GB` | Top up traffic at `https://app.dataimpulse.com/plans`, wait 60s, and re-run `Probe DataImpulse`. |
| `Only DataImpulse gateways (*.dataimpulse.com) are supported` | `Unsupported` | Non-DataImpulse host provided in `PROXY_SERVER` or custom probe field | Set `PROXY_SERVER=http://gw.dataimpulse.com:823`. |
| `DNS_FAILED` / `getaddrinfo failed` | `DNS_FAILURE` | Offline host network, corporate firewall, or misspelled `PROXY_SERVER` hostname | Verify DNS resolution (`nslookup gw.dataimpulse.com`) and outbound port `823` TCP access. |
| `SSL: UNEXPECTED_EOF_WHILE_READING` or `TIMEOUT` | `PROXY_CONNECTION_FAILURE` | Transient upstream tunnel drop on a sticky session | Retry once; if persistent, click **Probe DataImpulse** to mint a fresh `sessid`. |
| TikTok returns `Maximum number of attempts reached. Try again later.` | `PLATFORM_ATTEMPT_LIMIT` | Target platform flagged automated browser session / shared IP | Do not loop or bypass; honor cooldown and complete verification in a standard consumer browser. |
