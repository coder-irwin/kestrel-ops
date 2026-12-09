#!/usr/bin/env python3
"""Official Google Chrome Initialization & Supported Configuration Tests."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from browser_manager import TikTokBrowserManager, detect_supported_browsers
from mock_services.mock_phone_verification import MockPhoneVerificationServer
from telemetry import telemetry


class TestChromeBrowser(unittest.TestCase):
    def test_chrome_initialization_clean_navigation_and_shutdown(self) -> None:
        telemetry.reset()
        avail = detect_supported_browsers()
        self.assertIn("chrome", avail)

        srv = MockPhoneVerificationServer(mode="ok")
        url = srv.start()
        mgr = TikTokBrowserManager(engine="chrome", headless=True)
        try:
            page = mgr.start()
            # Supported browser behavior: no webdriver JS concealment
            self.assertTrue(page.evaluate("() => navigator.webdriver"))
            mgr.navigate(url)
            self.assertTrue(mgr.telemetry.page_loaded)
            self.assertTrue(bool(mgr.telemetry.actual_timezone))
            self.assertGreaterEqual(telemetry.browser_inits, 1)
        finally:
            mgr.close()
            srv.stop()
        self.assertIsNone(mgr._browser)
        self.assertIsNone(mgr._pw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
