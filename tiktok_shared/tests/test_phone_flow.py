#!/usr/bin/env python3
"""Mock Phone Verification Flow Tests (`IDLE -> VALIDATING -> SUBMISSION_RECORDED -> SUCCESS/REJECTED/RESTRICTED`)."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from browser_manager import TikTokBrowserManager
from mock_services.mock_phone_verification import MockPhoneVerificationServer
from rate_limiter import PersistentCooldownStore, RateLimitPolicy, SharedRateLimiter
from verification_manager import PhoneVerificationWorkflow, VerificationState


class TestPhoneFlow(unittest.TestCase):
    def test_mock_phone_success_and_429_attempt_limit_lockout(self) -> None:
        srv = MockPhoneVerificationServer(mode="ok", retry_after="90")
        url = srv.start()
        try:
            with tempfile.TemporaryDirectory() as tmpd:
                rl = SharedRateLimiter(
                    RateLimitPolicy(attempt_cooldown_sec=45.0),
                    cooldown_store=PersistentCooldownStore(Path(tmpd) / "cd.json"),
                )

                # Invalid short phone fails VALIDATING
                wf_bad = PhoneVerificationWorkflow(rate_limiter=rl)
                res_bad = wf_bad.run_submission("s0", "a0", "123", lambda: {"status_code": 200})
                self.assertEqual(res_bad.state, VerificationState.REJECTED)
                self.assertEqual(res_bad.outcome, "CLIENT_VALIDATION_ERROR")

                # 1. Clean mock phone verification succeeds via Official Chrome or Chromium fallback
                wf1 = PhoneVerificationWorkflow(rate_limiter=rl)
                bm = TikTokBrowserManager(engine="chrome", headless=True)
                try:
                    page = bm.start()
                    bm.navigate(url, rate_limiter=rl)

                    def _submit():
                        page.locator("input[name='mobile']").fill("2025550199")
                        page.locator("#send-code").click()
                        return bm.inspect_verification_outcome(settle_ms=400)

                    res = wf1.run_submission("s1", "a1", "+12025550199", _submit)
                    self.assertEqual(res.state, VerificationState.SUCCESS)
                    self.assertEqual(res.destination_masked, "***0199")
                    self.assertEqual(res.metadata["local_digits"], "2025550199")
                finally:
                    bm.close()

                # 2. HTTP 429 attempt limit -> triggers RESTRICTED, logs Retry-After=90.0, refuses retry
                srv.mode = "429_attempt_limit"
                wf2 = PhoneVerificationWorkflow(rate_limiter=rl)
                bm2 = TikTokBrowserManager(engine="chromium", headless=True)
                try:
                    page2 = bm2.start()
                    bm2.navigate(url, rate_limiter=rl)

                    def _submit_429():
                        page2.locator("input[name='mobile']").fill("2025550188")
                        page2.locator("#send-code").click()
                        return bm2.inspect_verification_outcome(settle_ms=400)

                    res_lim = wf2.run_submission("s2", "a2", "+12025550188", _submit_429)
                    self.assertEqual(res_lim.state, VerificationState.RESTRICTED)
                    self.assertEqual(res_lim.status_code, 429)
                    self.assertEqual(res_lim.retry_after_sec, 90.0)
                    self.assertTrue(res_lim.manual_handoff_required)
                finally:
                    bm2.close()
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
