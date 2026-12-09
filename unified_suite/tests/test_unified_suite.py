#!/usr/bin/env python3
"""Unit and API contract tests for the Kestrel Ops Control Plane (`unified_suite`)."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from unified_suite.app import app
from unified_suite.proxy_bridge import (
    mask_contact,
    redact_proxy_url,
    sanitize_account_record,
    validate_dataimpulse_proxy,
)


class TestProxyBridgeAndRedaction(unittest.TestCase):
    def test_redact_proxy_url_masks_credentials(self):
        masked = redact_proxy_url("http://myuser1234:supersecret@gw.dataimpulse.com:823")
        self.assertIn("gw.dataimpulse.com:823", masked)
        self.assertNotIn("supersecret", masked)
        self.assertNotIn("myuser1234", masked)

    def test_mask_contact_hides_pii(self):
        self.assertEqual(mask_contact("alice.turner@example.com"), "al***r@example.com")
        self.assertEqual(mask_contact("+14155550101"), "***0101")

    def test_sanitize_account_record_strips_secrets(self):
        rec = {
            "email": "bob@example.com",
            "password": "PlaintextPassword!",
            "email_password": "MailSecret!",
            "otp": "123456",
            "username": "bob_test",
            "status": "SUCCESS",
        }
        clean = sanitize_account_record(rec, "Instagram")
        self.assertEqual(clean["platform"], "Instagram")
        self.assertNotIn("password", clean)
        self.assertNotIn("email_password", clean)
        self.assertNotIn("otp", clean)
        self.assertNotIn("PlaintextPassword!", str(clean))
        self.assertNotIn("bob@example.com", str(clean))

    def test_validate_dataimpulse_rejects_non_dataimpulse_host(self):
        res = validate_dataimpulse_proxy("http://user:pass@proxy.otherprovider.io:8080")
        self.assertFalse(res["connected"])
        self.assertEqual(res["provider"], "Unsupported")


class TestUnifiedControlPlaneAPI(unittest.TestCase):
    def setUp(self):
        app.testing = True
        self.client = app.test_client()

    def test_index_renders_all_three_platforms(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode("utf-8")
        self.assertIn("YouTube Suite", html)
        self.assertIn("Instagram Suite", html)
        self.assertIn("TikTok Diagnostics", html)

    def test_health_and_overview_endpoints(self):
        h = self.client.get("/health")
        self.assertIn(h.status_code, (200, 503))
        h_data = h.get_json()
        self.assertIn("platforms", h_data)
        self.assertSetEqual(set(h_data["platforms"].keys()), {"youtube", "instagram", "tiktok"})

        ov = self.client.get("/api/overview")
        self.assertEqual(ov.status_code, 200)
        ov_data = ov.get_json()
        self.assertIn("youtube", ov_data)
        self.assertIn("instagram", ov_data)
        self.assertIn("tiktok", ov_data)
        self.assertIn("registry_totals", ov_data)

    def test_platform_status_and_taxonomy_endpoints(self):
        yt = self.client.get("/api/youtube/status")
        self.assertEqual(yt.status_code, 200)
        self.assertEqual(yt.get_json()["platform"], "youtube")

        ig = self.client.get("/api/instagram/status")
        self.assertEqual(ig.status_code, 200)
        self.assertEqual(ig.get_json()["platform"], "instagram")

        tt = self.client.get("/api/tiktok/status")
        self.assertEqual(tt.status_code, 200)
        self.assertEqual(tt.get_json()["platform"], "tiktok")

        tax = self.client.get("/api/tiktok/taxonomy")
        self.assertEqual(tax.status_code, 200)
        self.assertIn("PLATFORM_APPLICATION_ERROR", tax.get_json()["categories"])

    def test_unified_accounts_endpoint_contains_no_passwords(self):
        resp = self.client.get("/api/accounts?platform=all")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIn("accounts", data)
        raw_text = str(data).lower()
        self.assertNotIn("email_password", raw_text)
        self.assertNotIn("'password':", raw_text)

    def test_instagram_account_creation_endpoints(self):
        from unittest.mock import patch
        from unified_suite.app import get_coordinator

        rnd = self.client.get("/api/instagram/account/randomize")
        self.assertEqual(rnd.status_code, 200)
        rnd_data = rnd.get_json()
        self.assertIn("username", rnd_data)
        self.assertIn("password", rnd_data)
        self.assertIn("birthday", rnd_data)

        st = self.client.get("/api/instagram/account/status")
        self.assertEqual(st.status_code, 200)
        self.assertIn("is_running", st.get_json())

        bad = self.client.post("/api/instagram/account/create", json={"email": "only@example.com"})
        self.assertEqual(bad.status_code, 400)
        self.assertFalse(bad.get_json()["success"])

        coord = get_coordinator()
        creator = coord.instagram._mods["account_creator"]
        with patch.object(creator, "start_creation", return_value={"success": True, "message": "Started mock creation"}):
            ok = self.client.post(
                "/api/instagram/account/create",
                json={
                    "email": "user@example.com",
                    "email_password": "imap_secret_value",
                    "username": "kestrel_test_991",
                    "password": "acct_secret_value",
                },
            )
            self.assertEqual(ok.status_code, 200)
            self.assertTrue(ok.get_json()["success"])

        res = self.client.post("/api/instagram/account/resume")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["success"])

        html = self.client.get("/").data.decode("utf-8")
        self.assertIn("Instagram Account Creation", html)
        self.assertIn("btn-ig-create", html)


if __name__ == "__main__":
    unittest.main()
