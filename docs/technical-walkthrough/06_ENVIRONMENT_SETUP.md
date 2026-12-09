# 06 — Environment Setup Guide

## Runtime & System Requirements

- **Operating System**:
  - **Verified on**: macOS (Darwin arm64, Python `3.14.5`)
  - **Supported launchers on disk**: macOS (`.command` / `.sh`), Linux (`.sh`), Windows (`.bat`) *(Windows & Linux `.bat`/`.sh` launchers exist in repo; runtime verification in this handover was executed on macOS arm64).*
- **Python Version**: Python `3.11+` (`3.14.5` verified).
- **Network Access**:
  - Localhost loopback ports `5080` (unified), optional `5050` (Instagram standalone), optional `5055` (YouTube standalone).
  - Outbound HTTP/HTTPS for Playwright Chromium downloads, `gw.dataimpulse.com:823` proxy checks, `api.ipify.org`, and optional `tuesday.mxrouting.net:993` IMAP checks.

---

## Environment Variables Reference

Copy the template cleanly first:
```bash
cp .env.example .env
```

Never commit `.env` to Git or expose secrets in screenshots/logs. Below are all supported variables and their exact purpose:

| Variable | Module Consumer | Example / Default | Purpose |
|---|---|---|---|
| `UNIFIED_HOST` | `unified_suite/app.py` | `127.0.0.1` | Bind address for Unified Control Plane (`5080`) |
| `UNIFIED_PORT` | `unified_suite/app.py` | `5080` | Port for Unified Control Plane UI & API |
| `PROXY_SERVER` | `orchestrator.py`, `tiktok_shared` | `http://gw.dataimpulse.com:823` | Base DataImpulse residential proxy gateway |
| `PROXY_USER` / `PROXY_PASS` | `orchestrator.py`, `tiktok_shared` | *(user credentials)* | DataImpulse authentication credentials |
| `PROXY_COUNTRY` | `orchestrator.py`, `tiktok_shared` | `us` | Default DataImpulse geo-targeting suffix (`__cr.us`) |
| `PROXY_STICKY_TTL_MIN` | `tiktok_shared/config.py` | `30` | Sticky session lifetime (minutes) |
| `INSTAGRAM_PROXY` / `DEFAULT_PROXY` | `ig_ops_suite` | `http://user:pass@gw.dataimpulse.com:823` | Full authenticated DataImpulse URL |
| `INSTAGRAM_PROXY_REQUIRED` | `ig_ops_suite` | `false` | If `true`, health check marks offline if proxy probe fails |
| `INSTAGRAM_PORT` | `ig_ops_suite` | `5050` | Standalone Instagram backend port |
| `DEFAULT_IMAP_SERVER` / `DEFAULT_IMAP_PORT` | `ig_ops_suite` | `tuesday.mxrouting.net` / `993` | MXroute IMAP host for email OTP workflows |
| `SMSPOOL_API_KEY` | `ig_ops_suite` | *(optional API key)* | Needed only for SMSPool automated phone OTP features |
| `TARGET_URL`, `TARGET_VIEWS`, `CONCURRENCY` | `yt_watch_engine`, `youtube_adapter` | `https://youtu.be/...`, `10`, `4` | Default YouTube campaign parameters |
| `MIN_WATCH_SECONDS`, `MAX_WATCH_SECONDS`, `PLAYBACK_RATE`, `FORCE_144P` | `yt_watch_engine` | `120`, `122`, `2.0`, `true` | Watch duration bounds, playback speed, and `144p` bandwidth saving |

*(Warning: Do **NOT** export `HTTP_PROXY` / `HTTPS_PROXY` shell globals globally unless intentionally routing all OS Python traffic through a proxy—`tiktok_shared` explicitly isolates proxy env maps so localhost Flask calls never accidentally loop through the remote gateway.)*
