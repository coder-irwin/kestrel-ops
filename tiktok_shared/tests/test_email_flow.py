#!/usr/bin/env python3
"""Mock Email Verification Flow Tests (`IDLE -> VALIDATING -> SUBMISSION_RECORDED -> SUCCESS/REJECTED/RESTRICTED`)."""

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
from mock_services.mock_email_verification import MockEmailVerificationServer
from rate_limiter import PersistentCooldownStore, RateLimitPolicy, SharedRateLimiter
from verification_manager import EmailVerificationWorkflow, VerificationState


class TestEmailFlow(unittest.TestCase):
    def test_mock_email_success_and_app_attempt_limit_lockout(self) -> None:
        srv = MockEmailVerificationServer(mode="ok")
        url = srv.start()
        try:
            with tempfile.TemporaryDirectory() as tmpd:
                rl = SharedRateLimiter(
                    RateLimitPolicy(attempt_cooldown_sec=30.0),
                    cooldown_store=PersistentCooldownStore(Path(tmpd) / "cd.json"),
                )
                wf = EmailVerificationWorkflow(rate_limiter=rl)

                # Invalid email rejected at VALIDATING step
                bad_res = wf.run_submission("s0", "acct0", "not-an-email", lambda: {"status_code": 200})
                self.assertEqual(bad_res.state, VerificationState.REJECTED)
                self.assertEqual(bad_res.outcome, "CLIENT_VALIDATION_ERROR")

                # 1. Clean mock email flow succeeds via Playwright Chromium
                bm = TikTokBrowserManager(engine="chromium", headless=True)
                try:
                    page = bm.start()
                    bm.navigate(url, rate_limiter=rl)

                    def _submit():
                        page.locator("input[name='email']").fill("qa_user@example.com")
                        page.locator("#send-code").click()
                        return bm.inspect_verification_outcome(settle_ms=400)

                    res = wf.run_submission("s1", "acct1", "qa_user@example.com", _submit)
                    self.assertEqual(res.state, VerificationState.SUCCESS)
                    self.assertEqual(res.metadata["email_domain"], "example.com")
                    self.assertEqual(res.destination_masked, "qa***@example.com")
                finally:
                    bm.close()

                # 2. Server returns HTTP 200 with app-level attempt limit -> transitions to RESTRICTED & refuses retry
                srv.mode = "200_app_attempt_limit"
                wf2 = EmailVerificationWorkflow(rate_limiter=rl)
                bm2 = TikTokBrowserManager(engine="chromium", headless=True)
                try:
                    page2 = bm2.start()
                    bm2.navigate(url, rate_limiter=rl)

                    def _submit_limited():
                        page2.locator("input[name='email']").fill("locked_user@example.com")
                        page2.locator("#send-code").click()
                        return bm2.inspect_verification_outcome(settle_ms=400)

                    res_lim = wf2.run_submission("s2", "acct2", "locked_user@example.com", _submit_limited)
                    self.assertEqual(res_lim.state, VerificationState.RESTRICTED)
                    self.assertEqual(res_lim.outcome, "APP_ATTEMPT_LIMIT")
                    self.assertTrue(res_lim.manual_handoff_required)

                    # Subsequent submission refused cleanly without touching server
                    before_posts = srv.post_calls
                    res_blocked = wf2.run_submission("s3", "acct2", "locked_user@example.com", _submit_limited)
                    self.assertEqual(res_blocked.state, VerificationState.RESTRICTED)
                    self.assertEqual(srv.post_calls, before_posts)
                finally:
                    bm2.close()
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
