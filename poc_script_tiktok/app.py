#!/usr/bin/env python3
"""Standardized TikTok Controller & Web UI (`poc_script_tiktok`) powered by `tiktok_shared`.

Preserves local dashboard UX while eliminating stealth/fingerprint overrides,
standardizing DataImpulse sticky proxy diagnostics, supporting Chrome + Chromium,
tracking /passport/ responses, and halting safely when restrictions occur.
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import random
import socket
import sys
import threading
import time
from typing import Any, Dict, Optional
import webbrowser

if sys.platform.startswith("win"):
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

CURRENT_DIR = Path(__file__).resolve().parent
SHARED_DIR = CURRENT_DIR.parent / "tiktok_shared"
for p in (str(SHARED_DIR), str(CURRENT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from browser_manager import TikTokBrowserManager
from config import TikTokSharedConfig
from json_manager import SCHEMA_DEFINITION, json_manager
from manual_observer import ManualDiagnosticObserver
from proxy_manager import DataImpulseProxyManager
from rate_limiter import SharedRateLimiter
from session_manager import SessionManager
from structured_logger import structured_logger
from telemetry import telemetry
from verification_manager import VerificationState

FIRST_NAMES = ("Liam", "Noah", "Oliver", "James", "Elijah", "Lucas", "Emma", "Olivia", "Ava", "Sophia")
LAST_NAMES = ("Miller", "Davis", "Wilson", "Taylor", "Anderson", "Thomas", "Jackson", "White", "Harris", "Martin")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")

shared_cfg = TikTokSharedConfig.from_env(search_dirs=[CURRENT_DIR, CURRENT_DIR.parent])
proxy_mgr = DataImpulseProxyManager(shared_cfg)
rate_limiter = SharedRateLimiter()
session_mgr = SessionManager(default_ttl_sec=shared_cfg.session_ttl_sec)
diagnostic_observer = ManualDiagnosticObserver(logger_inst=structured_logger, project_name="poc_script_tiktok", signup_mode="manual")

active_browser_mgr: Optional[TikTokBrowserManager] = None
active_session_id: Optional[str] = None
_STATE_LOCK = threading.Lock()


def generate_tiktok_metadata(idx: int) -> Dict[str, str]:
    """Generates non-sensitive suggested TikTok test metadata (username & DOB)."""
    fn = random.choice(FIRST_NAMES).lower()
    ln = random.choice(LAST_NAMES).lower()
    username = f"{fn}_{ln}{random.randint(10, 999)}"
    dob = f"{random.choice(MONTHS)} {random.randint(1, 28)}, {random.randint(1994, 2001)}"
    return {
        "username": username,
        "email": f"{username}@example.com",
        "phone": "",
        "dob": dob,
        "notes": "",
    }


controller_state: Dict[str, Any] = {
    "account_number": 1,
    "max_accounts": 6,
    "is_browser_open": False,
    "verification_state": VerificationState.IDLE.value,
    "network": {
        "provider": "DataImpulse",
        "proxy_host": shared_cfg.proxy_server or "Not Configured",
        "session_id": "-",
        "exit_ip": "Pending Probe",
        "city": "-",
        "region": "-",
        "country": shared_cfg.proxy_country.upper(),
        "org_asn": "-",
        "asn_classification": "-",
    },
    "browser": {
        "engine": shared_cfg.browser_engine,
        "version": "-",
        "actual_timezone": shared_cfg.timezone_id or "host-default",
        "locale": shared_cfg.locale,
    },
    "current_credentials": generate_tiktok_metadata(1),
    "logs": ["[SYS] Standardized TikTok Controller Initialized (Supported Mode, DataImpulse Only)."],
}


def log_msg(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    entry = f"[{ts}] {msg}"
    with _STATE_LOCK:
        controller_state["logs"].append(entry)
        if len(controller_state["logs"]) > 60:
            controller_state["logs"].pop(0)
    print(entry, flush=True)


def close_browser_session() -> None:
    global active_browser_mgr, active_session_id
    if active_browser_mgr is not None:
        try:
            active_browser_mgr.close()
        except Exception:
            pass
        active_browser_mgr = None
    if active_session_id is not None:
        session_mgr.close_session(active_session_id)
        active_session_id = None
    controller_state["is_browser_open"] = False


def launch_supported_browser(
    mode: str = "phone",
    engine: Optional[str] = None,
    signup_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Launches Chrome or Playwright Chromium cleanly with DataImpulse sticky proxy diagnostics."""
    global active_browser_mgr, active_session_id

    chosen_engine = (engine or controller_state["browser"]["engine"] or shared_cfg.browser_engine).lower()
    if chosen_engine not in ("chrome", "chromium"):
        chosen_engine = "chrome"

    close_browser_session()

    acc_num = controller_state["account_number"]
    sess = session_mgr.create_session(browser_engine=chosen_engine)
    active_session_id = sess.session_id

    proxy_cfg = proxy_mgr.build_session_proxy(session_id=sess.session_id)
    proxy_rep = proxy_mgr.probe_connection(proxy_cfg=proxy_cfg, session_id=sess.session_id)
    diagnostic_observer.set_proxy_status(proxy_rep.to_dict())

    controller_state["network"] = {
        "provider": proxy_rep.provider,
        "proxy_host": (proxy_cfg or {}).get("server") or "None",
        "session_id": proxy_rep.sticky_session_id or "-",
        "exit_ip": proxy_rep.exit_ip or "Unavailable",
        "city": proxy_rep.city or "-",
        "region": proxy_rep.region or "-",
        "country": proxy_rep.country or "-",
        "org_asn": proxy_rep.org_asn or "-",
        "asn_classification": proxy_rep.asn_classification,
    }

    if not proxy_cfg or not proxy_rep.connected:
        reason = f"DataImpulse proxy failed [{proxy_rep.error_category}]: {proxy_rep.error_detail}"
        controller_state["verification_state"] = VerificationState.RESTRICTED.value
        log_msg(f"[!] {reason}")
        return {"success": False, "status": proxy_rep.error_category, "message": reason}

    log_msg(f"DataImpulse sticky IP ready: {proxy_rep.exit_ip} ({proxy_rep.org_asn} | {proxy_rep.asn_classification})")

    target_url = signup_url or (
        "https://www.tiktok.com/signup/phone-or-email/email"
        if mode == "email"
        else "https://www.tiktok.com/signup/phone-or-email/phone"
    )

    bm = TikTokBrowserManager(
        engine=chosen_engine,
        headless=shared_cfg.headless,
        proxy_cfg=proxy_cfg,
        locale=shared_cfg.locale,
        timezone_id=shared_cfg.timezone_id,
    )
    active_browser_mgr = bm

    try:
        page = bm.start()
        diagnostic_observer.attach(
            browser=bm._browser,
            page=page,
            engine=bm.telemetry.browser_engine,
            version=bm.telemetry.browser_version,
            actual_timezone=bm.telemetry.actual_timezone,
        )
        controller_state["is_browser_open"] = True
        controller_state["browser"] = {
            "engine": bm.telemetry.browser_engine,
            "version": bm.telemetry.browser_version,
            "actual_timezone": bm.telemetry.actual_timezone,
            "locale": shared_cfg.locale,
        }
        bm.navigate(target_url, rate_limiter=rate_limiter)
        diagnostic_observer.poll_dom_state(page)
        controller_state["verification_state"] = VerificationState.VALIDATING.value
        log_msg(f"Loaded {target_url} in {chosen_engine} ({bm.telemetry.browser_version}), tz={bm.telemetry.actual_timezone}")

        json_manager.save_account_record(
            account_index=acc_num,
            status="IN_PROGRESS",
            network_data=controller_state["network"],
            browser_data=controller_state["browser"],
            credentials=controller_state["current_credentials"],
        )
        return {"success": True, "url": target_url, "browser": controller_state["browser"]}
    except Exception as exc:
        log_msg(f"Browser error: {exc}")
        structured_logger.emit("poc_browser_error", level="ERROR", message=str(exc))
        close_browser_session()
        return {"success": False, "message": str(exc)}


def save_and_advance(metadata: Optional[Dict[str, Any]] = None) -> None:
    acc_num = controller_state["account_number"]
    if metadata:
        for k in ("username", "email", "phone", "dob", "notes"):
            if k in metadata:
                controller_state["current_credentials"][k] = metadata[k]

    json_manager.save_account_record(
        account_index=acc_num,
        status="RECORDED",
        network_data=controller_state["network"],
        browser_data=controller_state["browser"],
        credentials=controller_state["current_credentials"],
    )
    close_browser_session()
    controller_state["account_number"] += 1
    controller_state["current_credentials"] = generate_tiktok_metadata(controller_state["account_number"])
    controller_state["verification_state"] = VerificationState.IDLE.value
    log_msg(f"Saved sanitized record for #{acc_num}; ready for #{controller_state['account_number']}.")


class UIHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/status":
            self._json(200, controller_state)
            return
        if self.path == "/api/diagnostics":
            self._json(200, diagnostic_observer.get_snapshot())
            return
        if self.path == "/api/diagnostics/report":
            self._json(200, diagnostic_observer.build_unified_diagnostic_report())
            return
        if self.path == "/api/metrics":
            self._json(200, telemetry.get_summary())
            return
        if self.path == "/api/records":
            self._json(200, json_manager.load_all())
            return
        if self.path == "/api/schema":
            self._json(200, SCHEMA_DEFINITION)
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Signup Page Opener</title>
  <style>
    :root {
      --bg: #090d16;
      --card: #111827;
      --border: #1f2937;
      --text: #f9fafb;
      --muted: #9ca3af;
      --tiktok: #fe2c55;
      --instagram: #e1306c;
      --ok: #10b981;
      --err: #ef4444;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      min-height: 100vh;
      background: radial-gradient(circle at top, #131c31 0%, var(--bg) 60%);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px;
    }
    .panel {
      width: 100%;
      max-width: 600px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 28px;
      box-shadow: 0 20px 50px rgba(0,0,0,0.45);
    }
    h1 { font-size: 22px; font-weight: 700; margin-bottom: 6px; }
    .sub { color: var(--muted); font-size: 13px; margin-bottom: 20px; }
    .status-row {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 22px;
    }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      background: #0f172a;
      border: 1px solid #263248;
      color: var(--text);
    }
    .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
    .dot.ok { background: var(--ok); }
    .dot.err { background: var(--err); }
    .actions {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
    }
    @media (max-width: 540px) { .actions { grid-template-columns: 1fr; } }
    .btn {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 6px;
      padding: 18px 20px;
      border-radius: 12px;
      border: 1px solid #2a3447;
      background: #172033;
      color: var(--text);
      cursor: pointer;
      text-align: left;
      transition: transform .12s ease, border-color .15s ease, background .15s ease;
    }
    .btn:hover { transform: translateY(-1px); background: #1c273d; }
    .btn.tt:hover { border-color: var(--tiktok); }
    .btn.ig:hover { border-color: var(--instagram); }
    .btn-title { font-size: 15px; font-weight: 700; }
    .btn-sub { font-size: 12px; color: var(--muted); }
    .close-link {
      margin-left: 6px;
      color: #93c5fd;
      cursor: pointer;
      text-decoration: underline;
      font-weight: 500;
    }
    .feedback { margin-top: 16px; font-size: 13px; color: var(--muted); min-height: 20px; }
  </style>
</head>
<body>
  <main class="panel">
    <h1>Manual Signup Launcher</h1>
    <p class="sub">Standardized visible browser routed via DataImpulse proxy. Manual input only.</p>
    <div class="status-row">
      <div class="pill"><span id="px-dot" class="dot"></span><span id="px-text">Proxy: Checking...</span></div>
      <div class="pill"><span id="br-dot" class="dot"></span><span id="br-text">Browser: Idle</span><a id="close-link" class="close-link" style="display:none" onclick="closeWin()">Close</a></div>
    </div>
    <div class="actions">
      <button class="btn tt" onclick="openSignup('tiktok_signup', 'Open TikTok Signup Page')">
        <span class="btn-title">Open TikTok Signup Page</span>
        <span class="btn-sub">Manual entry &bull; Passive diagnostics</span>
      </button>
      <button class="btn ig" onclick="openSignup('instagram_signup', 'Open Instagram Signup Page')">
        <span class="btn-title">Open Instagram Signup Page</span>
        <span class="btn-sub">Manual entry &bull; Clean session</span>
      </button>
    </div>
    <div id="feedback" class="feedback">Select a signup page to launch a visible browser window.</div>
  </main>
  <script>
    async function refresh() {
      try {
        const res = await fetch('/api/status');
        const st = await res.json();
        const open = !!st.is_browser_open;
        const brDot = document.getElementById('br-dot');
        const brText = document.getElementById('br-text');
        const closeLink = document.getElementById('close-link');
        brDot.className = 'dot ' + (open ? 'ok' : '');
        brText.textContent = open ? ('Browser: Active (' + ((st.browser && st.browser.engine) || 'browser') + ')') : 'Browser: Idle';
        closeLink.style.display = open ? 'inline' : 'none';
        const pxIp = st.network && st.network.exit_ip && st.network.exit_ip !== 'Unavailable';
        document.getElementById('px-dot').className = 'dot ' + (pxIp ? 'ok' : '');
        document.getElementById('px-text').textContent = pxIp ? ('DataImpulse: Connected (' + st.network.exit_ip + ')') : 'DataImpulse: Ready';
      } catch (e) {}
    }
    async function openSignup(platform, label) {
      document.getElementById('feedback').textContent = 'Launching ' + label + '...';
      try {
        await fetch('/api/reopen', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({platform})
        });
        document.getElementById('feedback').textContent = label + ' launched.';
        setTimeout(refresh, 800);
      } catch (e) {
        document.getElementById('feedback').textContent = 'Launch failed: ' + e.message;
      }
    }
    async function closeWin() {
      await fetch('/api/close', {method: 'POST'});
      document.getElementById('feedback').textContent = 'Browser session closed.';
      refresh();
    }
    setInterval(refresh, 2500);
    window.onload = refresh;
  </script>
</body></html>"""
        self.wfile.write(html.encode("utf-8"))

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        data = json.loads(body or "{}")

        if self.path == "/api/reopen":
            platform = data.get("platform", "")
            signup_url = data.get("signup_url")
            if not signup_url:
                if platform == "instagram_signup":
                    signup_url = "https://www.instagram.com/accounts/emailsignup/"
                elif platform == "tiktok_signup":
                    signup_url = "https://www.tiktok.com/signup"
            mode = data.get("mode", "phone")
            engine = data.get("engine", shared_cfg.browser_engine)
            threading.Thread(
                target=launch_supported_browser,
                kwargs={"mode": mode, "engine": engine, "signup_url": signup_url},
                daemon=True,
            ).start()
            self._json(200, {"status": "launching"})
            return
        if self.path == "/api/close":
            close_browser_session()
            self._json(200, {"status": "closed"})
            return
        if self.path == "/api/save_next":
            save_and_advance(data)
            self._json(200, {"status": "ok", "account_number": controller_state["account_number"]})
            return
        self.send_response(404)
        self.end_headers()

    def _json(self, code: int, payload: Any) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def log_message(self, format, *args):
        return


def get_free_port(start_port: int = 4950) -> int:
    for port in range(start_port, start_port + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start_port


def main() -> None:
    port = get_free_port(4950)
    srv = HTTPServer(("127.0.0.1", port), UIHandler)
    log_msg(f"Dashboard server listening at http://127.0.0.1:{port}")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        webbrowser.open(f"http://127.0.0.1:{port}")
    except Exception:
        pass
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        close_browser_session()


if __name__ == "__main__":
    main()
