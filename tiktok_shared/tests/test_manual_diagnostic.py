#!/usr/bin/env python3
"""Tests for Phase 4 Observation-Only Manual Diagnostic Observer & Real-Time Dashboard."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from browser_manager import TikTokBrowserManager
from config import TikTokSharedConfig
from error_classifier import classify_diagnostic_event, distinguish_error_origin
from manual_dashboard import ManualDiagnosticController
from manual_observer import ManualDiagnosticObserver
from structured_logger import StructuredTelemetryLogger


class TestManualDiagnosticMode(unittest.TestCase):
    def test_classification_and_http_vs_app_distinction(self) -> None:
        self.assertEqual(distinguish_error_origin(429, None, ""), "HTTP_ERROR")
        self.assertEqual(distinguish_error_origin(200, 1109, "error"), "APPLICATION_ERROR")
        self.assertEqual(distinguish_error_origin(200, 0, "ok"), "OK")

        # Never assume HTTP 429 unless status_code == 429
        self.assertEqual(classify_diagnostic_event(status_code=200, error_code=1005, message_text="Unexpected error"), "APPLICATION_ERROR")
        self.assertEqual(classify_diagnostic_event(status_code=429), "HTTP_RATE_LIMIT")
        self.assertEqual(classify_diagnostic_event(status_code=403), "HTTP_ACCESS_RESTRICTION")
        self.assertEqual(classify_diagnostic_event(status_code=503), "NETWORK_ERROR")
        self.assertEqual(classify_diagnostic_event(failure_reason="net::ERR_PROXY_CONNECTION_FAILED"), "PROXY_ERROR")
        self.assertEqual(classify_diagnostic_event(is_browser_error=True), "BROWSER_ERROR")
        self.assertEqual(classify_diagnostic_event(is_form_validation=True, message_text="Invalid format"), "FORM_VALIDATION_ERROR")
        self.assertEqual(classify_diagnostic_event(status_code=200, error_code=1109, message_text="Maximum number of attempts reached"), "VERIFICATION_RESTRICTED")
        self.assertEqual(classify_diagnostic_event(status_code=200, error_code=1002, message_text="Invalid code rejected"), "VERIFICATION_REJECTED")
        self.assertEqual(classify_diagnostic_event(), "UNKNOWN")

    def test_observer_dom_network_redaction_and_disconnection_recovery(self) -> None:
        """Tests navigation, passive DOM tracking, /passport/ 200/403/429/503 + app errors, redaction & disconnect."""
        class MockTikTokApp(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/signup"):
                    self.send_response(200)
                    self.send_header("Set-Cookie", "ttwid=secret_cookie_val; Path=/")
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    html = """
                    <html><body>
                      <input id="inp" name="mobile" />
                      <div role="alert" id="val-msg" style="display:none">Please enter a valid number</div>
                      <button id="send-btn" disabled>Send code</button>
                      <a id="next-link" href="/step2?otp=123456&msToken=tok_abc">Next</a>
                      <script>
                        document.getElementById('inp').addEventListener('input', (e) => {
                          const ok = e.target.value.length >= 10;
                          document.getElementById('send-btn').disabled = !ok;
                          document.getElementById('val-msg').style.display = ok ? 'none' : 'block';
                        });
                        window.callPassport = async function(path) {
                          console.error('Debug failure for damini_004@meenasbeautysalon.com token Bearer secret123');
                          await fetch(path, {method: 'POST', headers: {'Authorization': 'Bearer top_secret_jwt'}});
                        };
                      </script>
                    </body></html>
                    """
                    self.wfile.write(html.encode("utf-8"))
                elif self.path.startswith("/step2"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body><h2>Step 2</h2></body></html>")
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                if self.path.startswith("/passport/ok"):
                    self.send_response(200)
                    body = {"message": "success", "data": {"description": "Sent"}}
                elif self.path.startswith("/passport/app_limit"):
                    self.send_response(200)
                    body = {"message": "error", "data": {"error_code": 1109, "description": "Maximum number of attempts reached. Try again later."}}
                elif self.path.startswith("/passport/app_err"):
                    self.send_response(200)
                    body = {"message": "error", "data": {"error_code": 1005, "description": "Service busy for (715) 944-0914"}}
                elif self.path.startswith("/passport/429"):
                    self.send_response(429)
                    body = {"data": {"error_code": 7, "description": "Too many requests"}}
                elif self.path.startswith("/passport/403"):
                    self.send_response(403)
                    body = {"data": {"error_code": 403, "description": "Forbidden"}}
                elif self.path.startswith("/passport/503"):
                    self.send_response(503)
                    body = {"message": "Unavailable"}
                else:
                    self.send_response(400)
                    body = {"message": "Bad"}
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(body).encode("utf-8"))

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockTikTokApp)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"

        try:
            with tempfile.TemporaryDirectory() as tmpd:
                logger_inst = StructuredTelemetryLogger(log_dir=Path(tmpd), name="test_manual_obs")
                obs = ManualDiagnosticObserver(logger_inst=logger_inst)
                bm = TikTokBrowserManager(engine="chromium", headless=True)
                try:
                    page = bm.start()
                    obs.attach(bm._browser, page, bm.telemetry.browser_engine, bm.telemetry.browser_version, bm.telemetry.actual_timezone)
                    bm.navigate(f"{base}/signup?msToken=secret_query_val&phone=7159440914")
                    obs.poll_dom_state(page)
                    snap = obs.get_snapshot()

                    # URL stripped of query params; Send code initially disabled
                    self.assertEqual(snap["page_state"]["current_url"], f"{base}/signup")
                    self.assertEqual(snap["page_state"]["send_code_button"], "disabled")

                    # Simulate manual operator typing sensitive input -> Send code becomes enabled; input value NEVER logged
                    page.locator("#inp").fill("(715) 944-0914")
                    obs.poll_dom_state(page)
                    self.assertEqual(obs.get_snapshot()["page_state"]["send_code_button"], "enabled")

                    # Trigger HTTP 200 OK, 200 APP_LIMIT, 200 APP_ERROR, 429, 403, 503 + console error with PII/secrets
                    for ep in ("ok", "app_limit", "app_err", "429", "403", "503"):
                        page.evaluate(f"() => window.callPassport('/passport/{ep}')")
                    page.wait_for_timeout(400)

                    # Manual navigation to /step2 with sensitive query params
                    page.locator("#next-link").click()
                    page.wait_for_timeout(300)
                    obs.poll_dom_state(page)

                    snap2 = obs.get_snapshot()
                    self.assertEqual(snap2["page_state"]["current_url"], f"{base}/step2")
                    self.assertTrue(snap2["page_state"]["restriction_active"])
                    for code in ("200", "403", "429", "503"):
                        self.assertGreaterEqual(snap2["http_status_counts"].get(code, 0), 1)

                    cats = {e["endpoint"]: (e["error_origin"], e["category"]) for e in snap2["recent_network_events"] if e.get("is_passport")}
                    self.assertEqual(cats["/passport/ok" if False else f"{base}/passport/ok"], ("OK", "UNKNOWN"))
                    self.assertEqual(cats[f"{base}/passport/app_limit"], ("APPLICATION_ERROR", "VERIFICATION_RESTRICTED"))
                    self.assertEqual(cats[f"{base}/passport/app_err"], ("APPLICATION_ERROR", "APPLICATION_ERROR"))
                    self.assertEqual(cats[f"{base}/passport/429"], ("HTTP_ERROR", "HTTP_RATE_LIMIT"))
                    self.assertEqual(cats[f"{base}/passport/403"], ("HTTP_ERROR", "HTTP_ACCESS_RESTRICTION"))
                    self.assertEqual(cats[f"{base}/passport/503"], ("HTTP_ERROR", "NETWORK_ERROR"))

                    # Simulate browser disconnection -> sets browser_connected False and records BROWSER_ERROR
                    bm._browser.close()
                    time.sleep(0.25)
                    snap3 = obs.get_snapshot()
                    self.assertFalse(snap3["browser"]["connected"])
                    self.assertTrue(any(t["category"] == "BROWSER_ERROR" for t in snap3["timeline"]))

                    # Verify zero sensitive values exist in written JSONL logs
                    raw_jsonl = (Path(tmpd) / "tiktok_shared_events.jsonl").read_text(encoding="utf-8")
                    for sensitive in (
                        "7159440914",
                        "(715) 944-0914",
                        "damini_004@meenasbeautysalon.com",
                        "secret_query_val",
                        "secret_cookie_val",
                        "top_secret_jwt",
                        "secret123",
                        "tok_abc",
                    ):
                        self.assertNotIn(sensitive, raw_jsonl)
                finally:
                    bm.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_dashboard_startup_updates_and_clean_relaunch_recovery(self) -> None:
        class MockSimplePage(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body><button>Send code</button></body></html>")

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockSimplePage)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        page_url = f"http://127.0.0.1:{srv.server_port}/signup"

        with tempfile.TemporaryDirectory() as tmpd:
            cfg = TikTokSharedConfig(browser_engine="chromium", headless=True, log_dir=Path(tmpd), data_dir=Path(tmpd))
            ctrl = ManualDiagnosticController(cfg=cfg, logger_inst=StructuredTelemetryLogger(log_dir=Path(tmpd), name="dash_test"))
            dash_url = ctrl.start_dashboard(port=0)
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with op.open(dash_url, timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn("TikTok Manual Interactive Diagnostic Console", r.read().decode("utf-8"))

                started = ctrl.launch_manual_session(engine="chromium", url=page_url, headless=True, use_proxy=False)
                self.assertTrue(started)

                deadline = time.time() + 10.0
                connected = False
                while time.time() < deadline:
                    with op.open(f"{dash_url}/api/diagnostics", timeout=5) as r:
                        data = json.loads(r.read().decode("utf-8"))
                    if data["browser"]["connected"] and data["page_state"]["current_url"] == page_url:
                        connected = True
                        break
                    time.sleep(0.25)
                self.assertTrue(connected)

                # Stop session cleanly, verify disconnected state & clean relaunch recovery
                ctrl.stop_manual_session()
                with op.open(f"{dash_url}/api/diagnostics", timeout=5) as r:
                    data_after = json.loads(r.read().decode("utf-8"))
                self.assertFalse(data_after["browser"]["connected"])

                restarted = ctrl.launch_manual_session(engine="chromium", url=page_url, headless=True, use_proxy=False)
                self.assertTrue(restarted)
                time.sleep(0.5)
                ctrl.stop_manual_session()
            finally:
                ctrl.stop_dashboard()
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
