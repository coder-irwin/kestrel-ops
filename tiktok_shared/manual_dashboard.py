#!/usr/bin/env python3
"""Interactive Manual TikTok Browser Launcher & Real-Time Diagnostic Dashboard.

Observation-only mode:
  - Opens headed Official Chrome or Playwright Chromium via TikTokBrowserManager
    with an isolated context and configured DataImpulse sticky proxy.
  - Operator manually types phone/email, clicks Send code, and enters any OTP.
  - Zero automated form interaction, zero retries, zero proxy rotation.
  - Streams live sanitized /passport/, DOM, console, and timeline diagnostics.
"""

from __future__ import annotations

import argparse
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
import threading
import time
from typing import Any, Dict, Optional
import webbrowser

try:
    from .browser_manager import TikTokBrowserManager
    from .config import TikTokSharedConfig, shared_config
    from .manual_observer import ManualDiagnosticObserver
    from .proxy_manager import DataImpulseProxyManager
    from .session_manager import SessionManager
    from .structured_logger import StructuredTelemetryLogger
except ImportError:
    from browser_manager import TikTokBrowserManager
    from config import TikTokSharedConfig, shared_config
    from manual_observer import ManualDiagnosticObserver
    from proxy_manager import DataImpulseProxyManager
    from session_manager import SessionManager
    from structured_logger import StructuredTelemetryLogger

TIKTOK_SIGNUP_URL = "https://www.tiktok.com/signup"

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>TikTok Manual Diagnostic Dashboard (Observation-Only)</title>
<style>
  :root { --bg:#090d16; --card:#111827; --elev:#1f2937; --border:#273244; --txt:#f3f4f6; --muted:#9ca3af; --ok:#22c55e; --warn:#f59e0b; --err:#ef4444; --acc:#3b82f6; }
  * { box-sizing:border-box; margin:0; padding:0; font-family:system-ui,-apple-system,sans-serif; }
  body { background:var(--bg); color:var(--txt); padding:20px; }
  .wrap { max-width:1280px; margin:0 auto; display:flex; flex-direction:column; gap:16px; }
  .banner { background:rgba(59,130,246,.12); border:1px solid rgba(59,130,246,.35); padding:14px 18px; border-radius:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; }
  .controls { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  select, input, button { background:var(--elev); color:var(--txt); border:1px solid var(--border); padding:8px 12px; border-radius:7px; font-size:13px; }
  button { cursor:pointer; font-weight:600; }
  .btn-primary { background:var(--acc); border-color:var(--acc); }
  .btn-danger { background:#991b1b; border-color:#b91c1c; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:14px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; display:flex; flex-direction:column; gap:10px; }
  .card h3 { font-size:14px; text-transform:uppercase; letter-spacing:.5px; color:var(--muted); }
  .kv { display:flex; justify-content:space-between; font-size:13px; border-bottom:1px solid rgba(255,255,255,.04); padding:5px 0; gap:10px; }
  .kv span:last-child { font-weight:600; text-align:right; word-break:break-all; }
  .pill { display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; }
  .pill-ok { background:rgba(34,197,94,.18); color:var(--ok); }
  .pill-err { background:rgba(239,68,68,.18); color:var(--err); }
  .pill-warn { background:rgba(245,158,11,.18); color:var(--warn); }
  table { width:100%; border-collapse:collapse; font-size:12px; }
  th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--border); }
  th { color:var(--muted); font-weight:600; }
  .scroll { max-height:240px; overflow:auto; }
  .mono { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; }
</style>
</head>
<body>
<div class="wrap">
  <div class="banner">
    <div>
      <h2>TikTok Manual Interactive Diagnostic Console</h2>
      <div style="font-size:12px;color:var(--muted);margin-top:4px;">Observation-only mode: Browser stays visible; human performs all form typing, Send code, and OTP actions. Zero passwords, phone numbers, emails, cookies, or tokens recorded.</div>
    </div>
    <div class="controls">
      <select id="sel-engine"><option value="chrome">Official Google Chrome</option><option value="chromium">Playwright Chromium</option></select>
      <button class="btn-primary" onclick="launchBrowser()">Launch Manual Browser</button>
      <button class="btn-danger" onclick="stopBrowser()">Close Browser</button>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <h3>Browser Status</h3>
      <div class="kv"><span>Connection</span><span id="br-conn">-</span></div>
      <div class="kv"><span>Engine</span><span id="br-eng">-</span></div>
      <div class="kv"><span>Version</span><span id="br-ver">-</span></div>
      <div class="kv"><span>Timezone</span><span id="br-tz">-</span></div>
    </div>
    <div class="card">
      <h3>Proxy Connectivity</h3>
      <div class="kv"><span>Provider</span><span id="px-prov">-</span></div>
      <div class="kv"><span>Status</span><span id="px-conn">-</span></div>
      <div class="kv"><span>Sticky Session / Exit IP</span><span id="px-ip">-</span></div>
      <div class="kv"><span>ASN / Latency</span><span id="px-asn">-</span></div>
    </div>
    <div class="card">
      <h3>Live Page State</h3>
      <div class="kv"><span>Sanitized URL</span><span id="pg-url">-</span></div>
      <div class="kv"><span>Send Code Button</span><span id="pg-btn">-</span></div>
      <div class="kv"><span>CAPTCHA Visible</span><span id="pg-cap">-</span></div>
      <div class="kv"><span>Restriction Observed</span><span id="pg-res">-</span></div>
    </div>
    <div class="card">
      <h3>HTTP Status Distribution</h3>
      <div id="http-dist" class="mono" style="font-size:13px;line-height:1.6;">None yet</div>
    </div>
  </div>

  <div class="card">
    <h3>Sanitized Network &amp; /passport/ Events</h3>
    <div class="scroll">
      <table>
        <thead><tr><th>Time</th><th>Method</th><th>Endpoint</th><th>HTTP</th><th>Origin</th><th>Category</th><th>Err Code</th><th>ms</th><th>Message</th></tr></thead>
        <tbody id="net-rows"></tbody>
      </table>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <h3>Signup Restriction &amp; Validation Events</h3>
      <div class="scroll mono" id="res-box">None observed</div>
    </div>
    <div class="card">
      <h3>Console Errors &amp; Failed Requests</h3>
      <div class="scroll mono" id="err-box">None observed</div>
    </div>
  </div>

  <div class="card">
    <h3>Timestamped Diagnostic Timeline</h3>
    <div class="scroll mono" id="timeline-box">Waiting for session...</div>
  </div>
</div>
<script>
async function launchBrowser() {
  const engine = document.getElementById('sel-engine').value;
  await fetch('/api/launch', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({engine})});
  refresh();
}
async function stopBrowser() {
  await fetch('/api/stop', {method:'POST'});
  refresh();
}
function pill(ok, txt) {
  return `<span class="pill ${ok ? 'pill-ok' : 'pill-err'}">${txt}</span>`;
}
async function refresh() {
  try {
    const r = await fetch('/api/diagnostics');
    const d = await r.json();
    document.getElementById('br-conn').innerHTML = pill(d.browser.connected, d.browser.connected ? 'CONNECTED' : (d.browser.crashed ? 'CRASHED' : 'DISCONNECTED'));
    document.getElementById('br-eng').innerText = d.browser.engine || '-';
    document.getElementById('br-ver').innerText = d.browser.version || '-';
    document.getElementById('br-tz').innerText = d.browser.actual_timezone || '-';

    document.getElementById('px-prov').innerText = d.proxy.provider || 'DataImpulse';
    document.getElementById('px-conn').innerHTML = pill(d.proxy.connected, d.proxy.connected ? 'CONNECTED' : (d.proxy.error_category || 'OFFLINE'));
    document.getElementById('px-ip').innerText = `${d.proxy.sticky_session_id || '-'} / ${d.proxy.exit_ip || '-'}`;
    document.getElementById('px-asn').innerText = `${d.proxy.org_asn || '-'} (${d.proxy.latency_ms ?? '-'} ms)`;

    document.getElementById('pg-url').innerText = d.page_state.current_url || '-';
    document.getElementById('pg-btn').innerText = d.page_state.send_code_button || 'absent';
    document.getElementById('pg-cap').innerText = d.page_state.captcha_visible ? 'YES' : 'NO';
    document.getElementById('pg-res').innerHTML = d.page_state.restriction_active ? '<span class="pill pill-err">RESTRICTED</span>' : '<span class="pill pill-ok">CLEAR</span>';

    const distKeys = Object.keys(d.http_status_counts || {});
    document.getElementById('http-dist').innerText = distKeys.length ? distKeys.map(k => `HTTP ${k}: ${d.http_status_counts[k]}`).join(' | ') : 'None yet';

    const netRows = (d.recent_network_events || []).slice().reverse().map(ev =>
      `<tr><td>${ev.timestamp.slice(11,19)}</td><td>${ev.method}</td><td>${ev.endpoint}</td><td>${ev.status ?? '-'}</td><td>${ev.error_origin}</td><td>${ev.category}</td><td>${ev.error_code ?? '-'}</td><td>${ev.duration_ms ?? '-'}</td><td>${ev.message || ''}</td></tr>`
    ).join('');
    document.getElementById('net-rows').innerHTML = netRows || '<tr><td colspan="9">No /passport/ or error events captured yet</td></tr>';

    const resItems = (d.restriction_events || []).map(r => `[${r.timestamp.slice(11,19)}] ${r.category} (${r.error_origin}) HTTP=${r.status ?? '-'} code=${r.error_code ?? '-'} :: ${r.message || ''}`);
    const valItems = (d.page_state.validation_messages || []).map(v => `[DOM_ALERT] ${v}`);
    document.getElementById('res-box').innerText = resItems.concat(valItems).join('\\n') || 'None observed';

    const errItems = (d.console_errors || []).map(c => `[CONSOLE ${c.type}] ${c.text}`).concat(
      (d.failed_requests || []).map(f => `[REQ_FAIL ${f.category}] ${f.method} ${f.endpoint} -> ${f.failure}`)
    );
    document.getElementById('err-box').innerText = errItems.join('\\n') || 'None observed';

    document.getElementById('timeline-box').innerText = (d.timeline || []).slice().reverse().map(
      t => `${t.timestamp.slice(11,19)} | ${t.category.padEnd(23)} | ${t.event} :: ${t.summary}`
    ).join('\\n') || 'Waiting...';
  } catch (e) {}
}
setInterval(refresh, 1500);
window.onload = refresh;
</script>
</body>
</html>"""


class ManualDiagnosticController:
    """Coordinates live local HTTP dashboard + observation-only Playwright browser thread."""

    def __init__(
        self,
        cfg: Optional[TikTokSharedConfig] = None,
        logger_inst: Optional[StructuredTelemetryLogger] = None,
    ):
        self.cfg = cfg or shared_config
        self.observer = ManualDiagnosticObserver(logger_inst=logger_inst)
        self.proxy_mgr = DataImpulseProxyManager(self.cfg)
        self.session_mgr = SessionManager(default_ttl_sec=self.cfg.session_ttl_sec)
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._server: Optional[ThreadingHTTPServer] = None
        self._server_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.dashboard_url: str = ""

    def start_dashboard(self, host: str = "127.0.0.1", port: int = 0) -> str:
        controller = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/api/diagnostics":
                    self._send_json(200, controller.observer.get_snapshot())
                    return
                if self.path == "/api/diagnostics/report":
                    self._send_json(200, controller.observer.build_unified_diagnostic_report())
                    return
                if self.path in ("/", "/index.html"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(DASHBOARD_HTML.encode("utf-8"))
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                try:
                    data = json.loads(raw or "{}")
                except Exception:
                    data = {}

                if self.path == "/api/launch":
                    eng = data.get("engine") or controller.cfg.browser_engine
                    url = data.get("url") or TIKTOK_SIGNUP_URL
                    headless = bool(data.get("headless", False))
                    use_proxy = bool(data.get("use_proxy", True))
                    started = controller.launch_manual_session(engine=eng, url=url, headless=headless, use_proxy=use_proxy)
                    self._send_json(200 if started else 409, {"started": started})
                    return
                if self.path == "/api/stop":
                    controller.stop_manual_session()
                    self._send_json(200, {"stopped": True})
                    return
                self.send_response(404)
                self.end_headers()

            def _send_json(self, code: int, payload: Any) -> None:
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode("utf-8"))

            def log_message(self, format, *args):
                return

        self._server = ThreadingHTTPServer((host, port), Handler)
        self._server_thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._server_thread.start()
        self.dashboard_url = f"http://{host}:{self._server.server_port}"
        return self.dashboard_url

    def stop_dashboard(self) -> None:
        self.stop_manual_session()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def launch_manual_session(
        self,
        engine: str = "chrome",
        url: str = TIKTOK_SIGNUP_URL,
        headless: bool = False,
        use_proxy: bool = True,
    ) -> bool:
        """Starts an isolated manual browser session on a dedicated worker thread."""
        with self._lock:
            if self._worker_thread and self._worker_thread.is_alive():
                return False
            self._stop_event.clear()

        def _worker() -> None:
            sess = self.session_mgr.create_session(browser_engine=engine)
            proxy_cfg = None
            if use_proxy and self.cfg.proxy_server and self.cfg.proxy_user:
                proxy_cfg = self.proxy_mgr.build_session_proxy(session_id=sess.session_id)
                rep = self.proxy_mgr.probe_connection(proxy_cfg=proxy_cfg, session_id=sess.session_id)
                self.observer.set_proxy_status(rep.to_dict())
                if not rep.connected:
                    self.session_mgr.close_session(sess.session_id, reason="proxy_failed")
                    return
            else:
                self.observer.set_proxy_status({"provider": "Direct (No Proxy)", "configured": False, "connected": True, "error_category": "NONE"})

            bm = TikTokBrowserManager(
                engine=engine,
                headless=headless,
                proxy_cfg=proxy_cfg,
                locale=self.cfg.locale,
                timezone_id=self.cfg.timezone_id,
                user_data_dir=None,  # Isolated fresh context
                nav_timeout_ms=self.cfg.nav_timeout_ms,
            )
            try:
                asyncio.run(bm.run_observed_session(url=url, observer=self.observer, stop_event=self._stop_event))
            finally:
                self.session_mgr.close_session(sess.session_id)

        self._worker_thread = threading.Thread(target=_worker, daemon=True)
        self._worker_thread.start()
        return True

    def stop_manual_session(self, wait_timeout_sec: float = 5.0) -> None:
        self._stop_event.set()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=wait_timeout_sec)


def main() -> int:
    parser = argparse.ArgumentParser(description="TikTok Manual Interactive Diagnostic Launcher")
    parser.add_argument("--browser", choices=["chrome", "chromium"], default=shared_config.browser_engine)
    parser.add_argument("--url", default=TIKTOK_SIGNUP_URL)
    parser.add_argument("--port", type=int, default=4960)
    parser.add_argument("--no-proxy", action="store_true", help="Launch without proxy (e.g. local mock testing)")
    args = parser.parse_args()

    ctrl = ManualDiagnosticController()
    dash_url = ctrl.start_dashboard(port=args.port)
    print(f"[OK] Live Diagnostic Dashboard: {dash_url}")
    print(f"[*] Launching isolated headed {args.browser} -> {args.url} (Observation-Only)")
    ctrl.launch_manual_session(engine=args.browser, url=args.url, headless=False, use_proxy=not args.no_proxy)
    try:
        webbrowser.open(dash_url)
    except Exception:
        pass
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[*] Stopping manual diagnostic dashboard cleanly...")
        ctrl.stop_dashboard()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
