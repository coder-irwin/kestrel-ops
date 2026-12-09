#!/usr/bin/env python3
"""Integration Tests for TikTok Diagnostics Hook inside `ig_ops_suite`."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

SUITE_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = SUITE_ROOT.parent
if str(SUITE_ROOT) not in sys.path:
    sys.path.insert(0, str(SUITE_ROOT))
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.append(str(WORKSPACE_ROOT))

from core.browser_manager import attach_tiktok_diagnostics, is_tiktok_target
from core.telemetry import telemetry as ig_telemetry
from playwright.sync_api import sync_playwright
from tiktok_shared.telemetry import telemetry as tt_telemetry


class TestInstagramSuiteTikTokIntegration(unittest.TestCase):
    def test_is_tiktok_target_and_passport_restriction_observer(self) -> None:
        self.assertTrue(is_tiktok_target("https://www.tiktok.com/signup"))
        self.assertFalse(is_tiktok_target("https://www.instagram.com/accounts/emailsignup/"))

        ig_telemetry.reset()
        tt_telemetry.reset()

        class MockTT(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(
                    b"<html><body><button onclick=\"fetch('/passport/web/send_code/',{method:'POST'})\">Send</button></body></html>"
                )

            def do_POST(self):
                self.send_response(429)
                self.send_header("Retry-After", "90")
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps({"data": {"error_code": 7, "description": "Maximum number of attempts reached. Try again later."}}).encode("utf-8")
                )

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockTT)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                b = pw.chromium.launch(headless=True)
                ctx = b.new_context()
                page = ctx.new_page()
                self.assertTrue(attach_tiktok_diagnostics(page, browser=b, engine="chromium", version=b.version))
                page.goto(f"http://127.0.0.1:{srv.server_port}/signup")
                page.locator("button").click()
                page.wait_for_timeout(400)
                ctx.close()
                b.close()
            self.assertGreaterEqual(ig_telemetry.http_429_count, 1)
            self.assertGreaterEqual(tt_telemetry.attempt_limit_events, 1)

            import server
            diag_resp = server.app.test_client().get("/api/tiktok/diagnostics")
            self.assertEqual(diag_resp.status_code, 200)
            diag_data = json.loads(diag_resp.data.decode("utf-8"))
            self.assertTrue(diag_data["page_state"]["restriction_active"])
            self.assertGreaterEqual(diag_data["http_status_counts"].get("429", 0), 1)
            rep_resp = server.app.test_client().get("/api/diagnostics/report")
            self.assertEqual(rep_resp.status_code, 200)
            rep_data = json.loads(rep_resp.data.decode("utf-8"))
            self.assertEqual(rep_data["schema_version"], "2.0.0")
            self.assertEqual(rep_data["overall_status"], "RESTRICTED")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_minimal_two_opener_dashboard_and_manual_launch_shutdown(self) -> None:
        import server
        from core.browser_manager import PLATFORM_PRESETS, browser_manager

        client = server.app.test_client()
        resp = client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode("utf-8")
        self.assertIn("Open TikTok Signup Page", html)
        self.assertIn("Open Instagram Signup Page", html)
        for hidden_label in (
            "Auto Account Creator",
            "Create Account",
            "Batch Mode",
            "Saved Accounts",
            "Custom URL",
            "Phone Verification",
            "Email Verification",
        ):
            self.assertNotIn(hidden_label, html)

        # Verify /api/browser/open maps both primary actions accurately without auto-submitting
        with patch.object(browser_manager, "launch_manual_browser", return_value={"success": True, "message": "ok"}) as mock_launch:
            r_tt = client.post("/api/browser/open", json={"platform": "tiktok_signup", "replace_active": True})
            self.assertEqual(r_tt.status_code, 200)
            self.assertEqual(mock_launch.call_args.kwargs["target_url"], PLATFORM_PRESETS["tiktok_signup"]["url"])
            self.assertTrue(mock_launch.call_args.kwargs["fresh_session"])
            self.assertTrue(mock_launch.call_args.kwargs["replace_active"])

            r_ig = client.post("/api/browser/open", json={"platform": "instagram_signup", "replace_active": True})
            self.assertEqual(r_ig.status_code, 200)
            self.assertEqual(mock_launch.call_args.kwargs["target_url"], PLATFORM_PRESETS["instagram_signup"]["url"])
            self.assertTrue(mock_launch.call_args.kwargs["fresh_session"])
            self.assertTrue(mock_launch.call_args.kwargs["replace_active"])

        # Verify manual browser open -> replace -> close submits ZERO forms against mock signup pages
        post_hits = []
        visited_paths = []

        class MockSignupPages(BaseHTTPRequestHandler):
            def do_GET(self):
                visited_paths.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(
                    b"<html><body><form method='POST'><input name='user'/><button type='submit'>Send code</button></form></body></html>"
                )

            def do_POST(self):
                post_hits.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockSignupPages)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        tt_mock = f"http://127.0.0.1:{srv.server_port}/tiktok/signup"
        ig_mock = f"http://127.0.0.1:{srv.server_port}/instagram/accounts/emailsignup/"
        try:
            with patch("core.network.network_validator.check_connectivity", return_value={"status": "online", "exit_ip": "203.0.113.1"}), \
                 patch("core.network.network_validator.parse_proxy", return_value=(True, "ok", {"server": None, "username": "", "password": ""})), \
                 patch("core.browser_manager.config.proxy_url", ""):
                res1 = browser_manager.launch_manual_browser(target_url=tt_mock, browser_type="chromium", fresh_session=True, replace_active=True)
                self.assertTrue(res1["success"])
                deadline = time.time() + 10.0
                while time.time() < deadline and "/tiktok/signup" not in visited_paths:
                    time.sleep(0.15)
                self.assertIn("/tiktok/signup", visited_paths)

                res2 = browser_manager.launch_manual_browser(target_url=ig_mock, browser_type="chromium", fresh_session=True, replace_active=True)
                self.assertTrue(res2["success"])
                deadline = time.time() + 10.0
                while time.time() < deadline and "/instagram/accounts/emailsignup/" not in visited_paths:
                    time.sleep(0.15)
                self.assertIn("/instagram/accounts/emailsignup/", visited_paths)

                close_res = browser_manager.close_browser()
                self.assertTrue(close_res["success"])
                deadline = time.time() + 6.0
                while time.time() < deadline and browser_manager.get_status()["is_running"]:
                    time.sleep(0.15)
                self.assertFalse(browser_manager.get_status()["is_running"])
                self.assertEqual(post_hits, [])
        finally:
            browser_manager.close_browser()
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
