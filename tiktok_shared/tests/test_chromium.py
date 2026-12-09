#!/usr/bin/env python3
"""Playwright Chromium Initialization, Navigation Latency & Shutdown Tests."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from browser_manager import TikTokBrowserManager
from mock_services.mock_email_verification import MockEmailVerificationServer
from telemetry import telemetry


class TestChromiumBrowser(unittest.TestCase):
    def test_chromium_initialization_navigation_and_clean_shutdown(self) -> None:
        telemetry.reset()
        srv = MockEmailVerificationServer(mode="ok")
        url = srv.start()
        mgr = TikTokBrowserManager(engine="chromium", headless=True, timezone_id="America/New_York")
        try:
            page = mgr.start()
            self.assertTrue(page.evaluate("() => navigator.webdriver"))
            self.assertEqual(mgr.telemetry.actual_timezone, "America/New_York")
            mgr.navigate(url)
            self.assertTrue(mgr.telemetry.page_loaded)
            self.assertEqual(telemetry.last_browser_engine, "chromium")
        finally:
            mgr.close()
            srv.stop()
        self.assertIsNone(mgr._context)
        self.assertIsNone(mgr._pw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
