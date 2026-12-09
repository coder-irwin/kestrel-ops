#!/usr/bin/env python3
"""Integration & Regression Tests for Migrated `tiktok_phone_webshare` (consuming `tiktok_shared`)."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
SHARED_DIR = BASE_DIR.parent / "tiktok_shared"
for p in (str(BASE_DIR), str(SHARED_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import app as tt_app
from mock_services.mock_email_verification import MockEmailVerificationServer
from mock_services.mock_phone_verification import MockPhoneVerificationServer
from proxy_manager import ProxyDiagnosticReport
from rate_limiter import PersistentCooldownStore, RateLimitPolicy, SharedRateLimiter
from stealth_engine import generate_stealth_profile, get_stealth_script
from verification_manager import VerificationState


def _mock_proxy_report() -> ProxyDiagnosticReport:
    return ProxyDiagnosticReport(
        provider="DataImpulse",
        configured=True,
        dns_ok=True,
        dns_ips=["127.0.0.1"],
        auth_ok=True,
        connected=True,
        sticky_session_id="migrated01",
        exit_ip="95.164.111.62",
        country="US",
        region="New York",
        city="New York City",
        org_asn="AS53856 NJ IX",
        timezone="America/New_York",
        asn_classification="RESIDENTIAL_ISP_OK",
        latency_ms=12.0,
        quota_status="OK",
        error_category="NONE",
        error_detail=None,
    )


class TestMigratedTikTokRunner(unittest.TestCase):
    def test_no_legacy_stealth_behavior(self) -> None:
        self.assertEqual(get_stealth_script(generate_stealth_profile()), "")

    def test_phone_and_email_end_to_end_flows_with_restriction_handoff(self) -> None:
        phone_srv = MockPhoneVerificationServer(mode="429_attempt_limit", retry_after="90")
        email_srv = MockEmailVerificationServer(mode="ok")
        phone_url = phone_srv.start()
        email_url = email_srv.start()
        try:
            with tempfile.TemporaryDirectory() as tmpd:
                tt_app.rate_limiter = SharedRateLimiter(
                    RateLimitPolicy(attempt_cooldown_sec=60.0),
                    cooldown_store=PersistentCooldownStore(Path(tmpd) / "cd.json"),
                )
                with patch.object(tt_app.proxy_mgr, "build_session_proxy", return_value={"server": None}), \
                     patch.object(tt_app.proxy_mgr, "probe_connection", return_value=_mock_proxy_report()), \
                     patch.object(tt_app, "save_sanitized_record", return_value=str(Path(tmpd) / "rec.json")):

                    # 1. Phone flow hits 429 attempt limit -> RESTRICTED + manual handoff, never retried
                    res_p1 = tt_app.run_verification_flow(
                        mode="phone",
                        destination="+12025550199",
                        browser_engine="chromium",
                        headless=True,
                        signup_url=phone_url,
                        interactive_wait=False,
                    )
                    self.assertEqual(res_p1.state, VerificationState.RESTRICTED)
                    self.assertTrue(res_p1.manual_handoff_required)
                    self.assertEqual(phone_srv.post_calls, 1)

                    # Second attempt immediately blocked before hitting browser
                    res_p2 = tt_app.run_verification_flow(
                        mode="phone",
                        destination="+12025550199",
                        browser_engine="chromium",
                        headless=True,
                        signup_url=phone_url,
                        interactive_wait=False,
                    )
                    self.assertEqual(res_p2.state, VerificationState.RESTRICTED)
                    self.assertEqual(phone_srv.post_calls, 1)

                    # 2. Independent Email flow succeeds cleanly on Chrome/Chromium
                    res_e1 = tt_app.run_verification_flow(
                        mode="email",
                        destination="qa_user@example.com",
                        browser_engine="chrome",
                        headless=True,
                        signup_url=email_url,
                        interactive_wait=False,
                    )
                    self.assertEqual(res_e1.state, VerificationState.SUCCESS)
                    self.assertEqual(res_e1.metadata["email_domain"], "example.com")
                    self.assertEqual(email_srv.post_calls, 1)
        finally:
            phone_srv.stop()
            email_srv.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
