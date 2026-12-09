#!/usr/bin/env python3
"""Cross-Module Regression, Redaction & Telemetry Integrity Tests (`tiktok_shared`)."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from structured_logger import StructuredTelemetryLogger, mask_destination, sanitize_text
from telemetry import telemetry


class TestSharedRegression(unittest.TestCase):
    def test_redaction_and_telemetry_summary(self) -> None:
        telemetry.reset()
        telemetry.record_browser_init(True, "chrome", "158.0")
        telemetry.record_proxy_check(True, exit_ip="95.164.111.62")
        telemetry.record_http_status(429)
        telemetry.record_navigation_latency(420.5)
        telemetry.record_attempt_limit()
        telemetry.record_verification_state("phone_verification", "RESTRICTED", "APP_ATTEMPT_LIMIT")

        snap = telemetry.get_summary()
        self.assertEqual(snap["browser_inits"], 1)
        self.assertEqual(snap["http_status_counts"]["429"], 1)
        self.assertEqual(snap["attempt_limit_events"], 1)
        self.assertEqual(snap["avg_navigation_latency_ms"], 420.5)
        self.assertIn("TIKTOK SHARED TELEMETRY SUMMARY", telemetry.format_execution_summary())

        self.assertEqual(mask_destination("harshita_001@example.com"), "ha***@example.com")
        scrubbed = sanitize_text("http://usr:secret@gw.dataimpulse.com:823?msToken=tok123")
        self.assertNotIn("secret", scrubbed)
        self.assertNotIn("tok123", scrubbed)

        with tempfile.TemporaryDirectory() as tmpd:
            sl = StructuredTelemetryLogger(log_dir=Path(tmpd), name="reg_log")
            rec = sl.emit("audit", password="p1", otp="123456", cookie="c=1", token="t=2", phone="+12025550199")
            self.assertEqual(rec["metadata"]["password"], "***REDACTED***")
            self.assertEqual(rec["metadata"]["otp"], "***REDACTED***")
            self.assertEqual(rec["metadata"]["cookie"], "***REDACTED***")
            self.assertEqual(rec["metadata"]["token"], "***REDACTED***")
            self.assertEqual(rec["metadata"]["phone"], "***0199")


if __name__ == "__main__":
    unittest.main(verbosity=2)
