#!/usr/bin/env python3
"""Integration & Regression Tests for Migrated `poc_script_tiktok`."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
SHARED_DIR = BASE_DIR.parent / "tiktok_shared"
for p in (str(SHARED_DIR), str(BASE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import app as poc_app
from json_manager import TikTokJSONStorageManager
from mock_services.mock_email_verification import MockEmailVerificationServer
from proxy_manager import ProxyDiagnosticReport
from stealth_engine import build_stealth_injection_script, generate_fingerprint_profile


class TestPocMigratedTool(unittest.TestCase):
    def test_legacy_stealth_disabled_and_sanitized_storage(self) -> None:
        prof = generate_fingerprint_profile(1, timezone="America/New_York")
        self.assertTrue(prof["stealth_disabled"])
        self.assertEqual(build_stealth_injection_script(prof), "")

        with tempfile.TemporaryDirectory() as tmpd:
            jm = TikTokJSONStorageManager(filepath=str(Path(tmpd) / "rec.json"))
            rec = jm.save_account_record(
                account_index=1,
                status="RECORDED",
                network_data={"provider": "DataImpulse", "exit_ip": "95.164.111.62", "org_asn": "AS53856"},
                browser_data={"engine": "chromium", "version": "159.0", "actual_timezone": "America/New_York"},
                credentials={"username": "qa_u1", "email": "harshita_001@example.com", "dob": "May 1, 1997"},
            )
            self.assertEqual(rec["credentials"]["email_masked"], "ha***@example.com")
            self.assertNotIn("password", rec["credentials"])

    def test_launch_supported_browser_with_mock_site_and_clean_close(self) -> None:
        srv = MockEmailVerificationServer(mode="ok")
        url = srv.start()
        fake_rep = ProxyDiagnosticReport(
            provider="DataImpulse",
            configured=True,
            dns_ok=True,
            dns_ips=["127.0.0.1"],
            auth_ok=True,
            connected=True,
            sticky_session_id="poc01",
            exit_ip="95.164.111.62",
            country="US",
            region="New York",
            city="New York City",
            org_asn="AS53856 NJ IX",
            timezone="America/New_York",
            asn_classification="RESIDENTIAL_ISP_OK",
            latency_ms=10.0,
            quota_status="OK",
            error_category="NONE",
            error_detail=None,
        )
        try:
            with patch.object(poc_app.proxy_mgr, "build_session_proxy", return_value={"server": None}), \
                 patch.object(poc_app.proxy_mgr, "probe_connection", return_value=fake_rep), \
                 patch.object(poc_app.shared_cfg, "headless", True):
                res = poc_app.launch_supported_browser(mode="email", engine="chromium", signup_url=url)
                self.assertTrue(res["success"])
                self.assertEqual(res["browser"]["engine"], "chromium")
                poc_app.close_browser_session()
                self.assertFalse(poc_app.controller_state["is_browser_open"])
        finally:
            srv.stop()

    def test_minimal_two_opener_ui_and_routes(self) -> None:
        from http.server import ThreadingHTTPServer
        import json
        import threading
        import urllib.request

        srv = ThreadingHTTPServer(("127.0.0.1", 0), poc_app.UIHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with op.open(base, timeout=5) as r:
                self.assertEqual(r.status, 200)
                html = r.read().decode("utf-8")
            self.assertIn("Open TikTok Signup Page", html)
            self.assertIn("Open Instagram Signup Page", html)
            self.assertNotIn("sel-mode", html)
            self.assertNotIn("Save Sanitized Record", html)
            with op.open(f"{base}/api/diagnostics/report", timeout=5) as rr:
                self.assertEqual(rr.status, 200)
                rep = json.loads(rr.read().decode("utf-8"))
                self.assertEqual(rep["project_name"], "poc_script_tiktok")
                self.assertEqual(rep["schema_version"], "2.0.0")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
