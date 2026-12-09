#!/usr/bin/env python3
"""Session Isolation, Persistence & TTL Expiration Tests."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from browser_manager import TikTokBrowserManager
from session_manager import SessionManager
from telemetry import telemetry


class TestSessions(unittest.TestCase):
    def setUp(self) -> None:
        telemetry.reset()

    def test_session_ttl_expiration_and_cleanup(self) -> None:
        sm = SessionManager(default_ttl_sec=1)
        rec = sm.create_session("chromium", sticky_proxy_session="s123", session_id="sess_a", ttl_sec=1)
        self.assertTrue(sm.validate_session(rec.session_id))
        self.assertEqual(sm.active_count(), 1)
        time.sleep(1.05)
        self.assertFalse(sm.validate_session(rec.session_id))
        self.assertEqual(telemetry.session_expirations, 1)
        sm.close_session(rec.session_id)
        self.assertEqual(sm.active_count(), 0)

    def test_persistent_and_isolated_browser_cookie_contexts(self) -> None:
        class CookieHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/login":
                    self.send_response(200)
                    self.send_header("Set-Cookie", "tt_test_sid=persisted_val; Max-Age=3600; Path=/")
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body>logged in</body></html>")
                else:
                    ck = self.headers.get("Cookie", "")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(f"<html><body><div id='ck'>{ck}</div></body></html>".encode("utf-8"))

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), CookieHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        try:
            with tempfile.TemporaryDirectory() as profile_dir:
                m1 = TikTokBrowserManager(engine="chromium", headless=True, user_data_dir=profile_dir)
                try:
                    m1.start()
                    m1.navigate(f"{base}/login")
                finally:
                    m1.close()

                # Persistent profile retains cookie across restart
                m2 = TikTokBrowserManager(engine="chromium", headless=True, user_data_dir=profile_dir)
                try:
                    p2 = m2.start()
                    m2.navigate(f"{base}/check")
                    self.assertIn("tt_test_sid=persisted_val", p2.locator("#ck").inner_text())
                finally:
                    m2.close()

                # Temporary isolated context does NOT inherit persistent cookies
                m3 = TikTokBrowserManager(engine="chromium", headless=True, user_data_dir=None)
                try:
                    p3 = m3.start()
                    m3.navigate(f"{base}/check")
                    self.assertEqual(p3.locator("#ck").inner_text().strip(), "")
                finally:
                    m3.close()
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
