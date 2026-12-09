# 11 — Complete Deployment Guide

Distinguishes **verified existing deployment mechanisms** from **recommended production deployment architectures**.

---

## 1. Local & Workstation Deployment *(Implemented & Verified)*

Use on macOS, Linux, or Windows workstations where headed Chrome/Chromium windows may need visual display access:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
cp .env.example .env
./unified_suite/start_unified.sh
```
Access locally at `http://127.0.0.1:5080`.

---

## 2. Linux VPS / Dedicated Server Deployment *(Proposed Production Pattern)*

When deploying `unified_suite` cleanly to an Ubuntu/Debian VPS without a desktop display server:

### Process Management (`systemd` Example Unit — Proposed)
Create `/etc/systemd/system/kestrel-unified.service`:
```ini
[Unit]
Description=Kestrel Ops Control Plane
After=network.target

[Service]
Type=simple
User=kestrel
WorkingDirectory=/opt/kestrel_work
Environment="UNIFIED_HOST=127.0.0.1"
Environment="UNIFIED_PORT=5080"
ExecStart=/opt/kestrel_work/.venv/bin/python /opt/kestrel_work/unified_suite/app.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```
*(Note: Ensure YouTube campaigns run with `headless=true` when no X11/Xvfb server is present; headed manual Instagram/TikTok browser inspection requires Xvfb + VNC/noVNC or SSH X-forwarding.)*

### Reverse Proxy, Authentication & HTTPS *(Proposed & Recommended Before Remote Exposure)*
`unified_suite/app.py` binds to `127.0.0.1` without built-in login auth. Put **Nginx or Caddy** in front with TLS + Basic Auth (or SSO):
```nginx
server {
    listen 443 ssl;
    server_name ops.example.com;

    auth_basic "Kestrel Ops Operator Access";
    auth_basic_user_file /etc/nginx/.htpasswd;

    location / {
        proxy_pass http://127.0.0.1:5080;
        proxy_set_header Host $host;
        proxy_buffering off;       # Required for /api/events SSE streaming
        proxy_read_timeout 3600s;
    }
}
```

---

## 3. Docker & Cloud Notes *(Gap Disclosure)*

- No `Dockerfile` exists inside `unified_suite/` today (a `Dockerfile` exists in sibling repo `shopwave`, not here). If containerizing `unified_suite`, base off Microsoft's official Playwright Python image (`mcr.microsoft.com/playwright/python`) rather than bare `python:3.11-slim` so Chromium OS shared libraries work cleanly out of the box.

---

## 4. Backups, Updating & Rollback

- **Backups**: Snapshot `yt_watch_engine/results/`, `ig_ops_suite/data/instagram_state.json`, `created_accounts.json`, and redacted registry JSONs (store `.env` backups separately in an encrypted vault).
- **Update & Rollback**: Tag working Git commits before deploying (`git tag pre-deploy-$(date +%F)`), pull changes, run `.venv/bin/pip install -r requirements.txt`, execute `.venv/bin/python -m unittest discover -s unified_suite/tests -v`, and restart `unified_suite`.
