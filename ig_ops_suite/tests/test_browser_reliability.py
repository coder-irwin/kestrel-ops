#!/usr/bin/env python3
"""Tests for AsyncBrowserPool Lifecycle, Session Persistence, Timeout Retries & Crash/Shutdown Handling."""

from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.browser_manager import AsyncBrowserPool, goto_with_retry
from core.telemetry import telemetry


class BrowserReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        class MockSiteHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/set-cookie":
                    self.send_response(200)
                    self.send_header("Set-Cookie", "ig_session_test=abc123; Path=/")
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body><h1>Cookie Set</h1></body></html>")
                elif self.path == "/check":
                    cookie_hdr = self.headers.get("Cookie", "")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(f"<html><body><div id='cookie'>{cookie_hdr}</div></body></html>".encode("utf-8"))
                elif self.path == "/slow-once":
                    import time
                    if not hasattr(self.server, "slow_count"):
                        self.server.slow_count = 0
                    self.server.slow_count += 1
                    if self.server.slow_count == 1:
                        time.sleep(1.0)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body><p id='ok'>Recovered</p></body></html>")
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<html><body>Ready</body></html>")

            def log_message(self, format, *args):
                return

        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), MockSiteHandler)
        cls.srv_thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.srv_thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self) -> None:
        telemetry.reset()

    def test_browser_initialization_reuse_session_persistence_and_shutdown(self) -> None:
        async def _scenario():
            pool = AsyncBrowserPool(context_ttl_sec=600)
            try:
                # 1. Initialize first browser & context
                h1 = await pool.acquire(browser_choice="chromium", headless=True, reuse_browser=True)
                self.assertTrue(h1.is_healthy())
                browser_id_1 = id(h1.browser)

                # Verify cookie persistence across page navigations within the session context
                await goto_with_retry(h1.page, f"{self.base_url}/set-cookie", max_retries=1, timeout_ms=10_000)
                await goto_with_retry(h1.page, f"{self.base_url}/check", max_retries=1, timeout_ms=10_000)
                cookie_text = await h1.page.locator("#cookie").inner_text()
                self.assertIn("ig_session_test=abc123", cookie_text)

                await pool.release(h1)

                # 2. Second acquire reuses the same browser process while giving a clean isolated context (no leaked cookies)
                h2 = await pool.acquire(browser_choice="chromium", headless=True, reuse_browser=True)
                self.assertEqual(id(h2.browser), browser_id_1)
                await goto_with_retry(h2.page, f"{self.base_url}/check", max_retries=1, timeout_ms=10_000)
                isolated_text = await h2.page.locator("#cookie").inner_text()
                self.assertEqual(isolated_text.strip(), "")

                # 3. Timeout handling & retry recovery on slow navigation
                self.srv.slow_count = 0
                await goto_with_retry(h2.page, f"{self.base_url}/slow-once", max_retries=2, timeout_ms=350)
                recovered_text = await h2.page.locator("#ok").inner_text()
                self.assertEqual(recovered_text, "Recovered")
                self.assertGreaterEqual(telemetry.retry_attempts, 1)

                # 4. Simulated browser disconnect triggers expiration telemetry and fresh relaunch next acquire
                await h2.browser.close()
                self.assertFalse(h2.is_healthy())
                await pool.release(h2)
                self.assertGreaterEqual(telemetry.session_expirations, 1)

                h3 = await pool.acquire(browser_choice="chromium", headless=True, reuse_browser=True)
                self.assertTrue(h3.is_healthy())
                self.assertNotEqual(id(h3.browser), browser_id_1)
                await pool.release(h3)
            finally:
                await pool.close_loop_resources()

        asyncio.run(_scenario())

    def test_browser_init_failure_records_telemetry(self) -> None:
        from unittest.mock import patch

        async def _fail_init():
            pool = AsyncBrowserPool(context_ttl_sec=60)
            try:
                with patch(
                    "core.browser_manager.resolve_playwright_target",
                    side_effect=lambda pw, choice: (pw.chromium, {"executable_path": "/nonexistent/missing_browser_bin"}, "BrokenChromium"),
                ):
                    with self.assertRaises(Exception):
                        await pool.acquire(
                            browser_choice="chromium",
                            headless=True,
                            reuse_browser=False,
                        )
                self.assertGreaterEqual(telemetry.browser_init_failures, 1)
            finally:
                await pool.close_loop_resources()

        asyncio.run(_fail_init())


if __name__ == "__main__":
    unittest.main(verbosity=2)
