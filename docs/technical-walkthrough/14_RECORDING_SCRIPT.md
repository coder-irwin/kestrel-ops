# 14 — Video Tutorial & Technical Screen-Recording Script

Complete 11-chapter screen-recording blueprint (~20–25 minutes total). Keep terminal font >= 15pt and **never open `.env` on camera**.

---

## Chapter 1 — Introduction (~1:30)
- **Screen**: Open `http://127.0.0.1:5080` showing the 4-tab Kestrel Ops Control Plane.
- **Commands**: None (visual intro).
- **Verbal Script**: Explain how the workspace combines YouTube view automation, Instagram safety/browser/IMAP tooling, and TikTok diagnostic telemetry into one dashboard (`:5080`), enforcing DataImpulse-only proxy probing and automatic secret redaction.

## Chapter 2 — Repository Tour (~2:00)
- **Screen**: VS Code / terminal tree view of `kestrel-ops`.
- **Commands**: `ls -la && ls -la unified_suite unified_suite/adapters`
- **Verbal Script**: Contrast standalone suites (`yt_watch_engine`, `ig_ops_suite`, `tiktok_shared`) with the new `unified_suite/` integration layer and `docs/technical-walkthrough/`.

## Chapter 3 — Architecture (~2:30)
- **Screen**: Open [01_system_architecture.md](diagrams/01_system_architecture.md) and [02_runtime_ports_topology.md](diagrams/02_runtime_ports_topology.md).
- **Verbal Script**: Walk through adapter isolation (`InstagramAdapter`, `TikTokAdapter`, `YouTubeAdapter`), `:5055` daemon delegation vs in-process asyncio workers, and the SSE `event_queue`.

## Chapter 4 — Tools and Integrations (~2:30)
- **Screen**: Open `unified_suite/proxy_bridge.py` and `tiktok_shared/error_classifier.py`.
- **Commands**: Show live `curl -s http://127.0.0.1:5080/api/tiktok/taxonomy | head -n 30`
- **Verbal Script**: Explain DataImpulse sticky sessions (`__cr.us;sessid.<hex>`), `sanitize_account_record()` PII/password stripping, MXroute IMAP checking, and the 15-category error classifier.

## Chapter 5 — Environment Setup (~1:30)
- **Screen**: Show `.env.example` (**NOT** `.env`!) in editor.
- **Commands**: `cat .env.example`
- **Verbal Script**: Explain `UNIFIED_PORT`, `PROXY_SERVER` / `PROXY_USER` / `PROXY_PASS`, `INSTAGRAM_PROXY_REQUIRED`, `DEFAULT_IMAP_SERVER`, and YouTube campaign defaults.

## Chapter 6 — Installation (~2:00)
- **Screen**: Clean terminal in project root.
- **Commands**:
  ```bash
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
  .venv/bin/python -m playwright install chromium
  ```
- **Expected Output**: Dependencies installed (`Flask==3.1.3`, `playwright>=1.64.0`, etc.) cleanly.

## Chapter 7 — Application Startup & Health Check (~1:30)
- **Screen**: Terminal + browser side-by-side.
- **Commands**:
  ```bash
  ./unified_suite/start_unified.sh
  curl -s http://127.0.0.1:5080/health
  ```
- **Expected Output**: Server banner printing `Dashboard URL : http://127.0.0.1:5080` and `/health` returning `200 OK` with `"healthy": true`.

## Chapter 8 — Feature Demonstration (~4:00)
- **Screen**: Browser on `http://127.0.0.1:5080`.
- **Actions**:
  1. Click **Probe DataImpulse** -> highlight masked IP, latency, and instant SSE event line.
  2. Switch to **YouTube Suite** tab -> review `1,000` sessions / `94.9%` success / `144p` bandwidth saved metrics.
  3. Switch to **Instagram Suite** tab -> click **Re-Assess Safety Gate**.
  4. Switch to **TikTok Diagnostics** tab -> inspect the 15-category Error Taxonomy table.
  5. Return to **Overview & Registry** -> filter by platform confirming masked contacts and zero plaintext passwords.

## Chapter 9 — Logs and Troubleshooting (~2:00)
- **Screen**: Terminal showing automated test output + `12_TROUBLESHOOTING.md`.
- **Commands**:
  ```bash
  .venv/bin/python -m unittest discover -s unified_suite/tests -v
  lsof -iTCP:5080 -sTCP:LISTEN -n -P
  ```
- **Verbal Script**: Explain diagnosing HTTP `407` quota errors, port conflicts, and anti-bot challenge halts cleanly.

## Chapter 10 — Deployment (~1:30)
- **Screen**: Open `11_DEPLOYMENT_GUIDE.md`.
- **Verbal Script**: Walk through `systemd` unit setup and Nginx HTTPS + Basic Auth reverse-proxy rules (`proxy_buffering off` for SSE streaming).

## Chapter 11 — Conclusion (~1:00)
- **Screen**: Return to **Overview** dashboard + `docs/technical-walkthrough/15_VERIFICATION_CHECKLIST.md`.
- **Verbal Script**: Recap architecture cleanly, point viewers to `README.md`, and wrap up.
