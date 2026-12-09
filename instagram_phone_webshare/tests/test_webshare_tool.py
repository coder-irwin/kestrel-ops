"""Unit Tests for Migrated `instagram_phone_webshare` (DataImpulse Only, Zero Stealth, Sanitized Storage)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARED_DIR = str(Path(BASE_DIR).parent / "tiktok_shared")
for _p in (SHARED_DIR, BASE_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import app as ig_app
from proxy_manager import ProxyDiagnosticReport
from stealth_engine import generate_stealth_profile, get_stealth_script


class TestInstagramDataImpulseTool(unittest.TestCase):
    def test_no_legacy_stealth_or_webshare_symbols(self) -> None:
        self.assertFalse(hasattr(ig_app, "WEBSHARE_HOST"))
        self.assertFalse(hasattr(ig_app, "WEBSHARE_PASS"))
        profile = generate_stealth_profile()
        self.assertTrue(profile["stealth_disabled"])
        self.assertEqual(get_stealth_script(profile), "")

    def test_dataimpulse_only_proxy_resolution_mocked(self) -> None:
        fake_rep = ProxyDiagnosticReport(
            provider="DataImpulse",
            configured=True,
            dns_ok=True,
            dns_ips=["127.0.0.1"],
            auth_ok=True,
            connected=True,
            sticky_session_id="ig01abcd",
            exit_ip="82.41.242.1",
            country="US",
            region="New York",
            city="New York City",
            org_asn="AS6079 RCN",
            timezone="America/New_York",
            asn_classification="RESIDENTIAL_ISP_OK",
            latency_ms=15.0,
            quota_status="OK",
            error_category="NONE",
            error_detail=None,
        )
        with patch.dict(
            os.environ,
            {
                "PROXY_SERVER": "http://gw.dataimpulse.com:823",
                "PROXY_USER": "mock_user",
                "PROXY_PASS": "mock_pass",
            },
        ), patch("app.DataImpulseProxyManager.probe_connection", return_value=fake_rep):
            proxy = ig_app.resolve_working_proxy()
        self.assertEqual(proxy["provider"], "DataImpulse")
        self.assertEqual(proxy["exit_ip"], "82.41.242.1")
        self.assertIn("sessid.", proxy["username"])

    def test_sanitized_record_saving_no_plaintext_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmpd:
            ig_app.save_account_record(
                {
                    "timestamp": "2026-12-05T00:00:00Z",
                    "status": "ACCOUNT_CREATED",
                    "phone": "+12025550199",
                    "username": "test_verified_user",
                    "full_name": "Test Verified",
                    "password": "Password123!#Ig",
                    "dob": "July 12, 1994",
                    "network": {"provider": "DataImpulse", "exit_ip": "82.41.242.1"},
                },
                data_dir=tmpd,
            )
            json_path = Path(tmpd) / "instagram_phone_accounts.json"
            txt_path = Path(tmpd) / "accounts.txt"
            self.assertTrue(json_path.is_file())
            self.assertTrue(txt_path.is_file())
            raw_json = json_path.read_text(encoding="utf-8")
            raw_txt = txt_path.read_text(encoding="utf-8")
            for secret in ("Password123!#Ig", "2025550199"):
                self.assertNotIn(secret, raw_json)
                self.assertNotIn(secret, raw_txt)
            parsed = json.loads(raw_json)
            self.assertEqual(parsed["accounts"][0]["phone_masked"], "***0199")


if __name__ == "__main__":
    unittest.main(verbosity=2)
