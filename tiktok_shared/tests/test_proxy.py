#!/usr/bin/env python3
"""DataImpulse Proxy Authentication, Sticky Diagnostics, Timeout & ASN Classification Tests."""

from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config import TikTokSharedConfig
from proxy_manager import DataImpulseProxyManager, classify_asn_hint, format_dataimpulse_sticky_config
from telemetry import telemetry


class TestDataImpulseProxy(unittest.TestCase):
    def setUp(self) -> None:
        telemetry.reset()

    def test_sticky_session_formatting_and_asn_classification(self) -> None:
        px = format_dataimpulse_sticky_config("gw.dataimpulse.com:823", "user_x", "pass_x", session_id="abcd9999", country="us", ttl_minutes=30)
        self.assertEqual(px["provider"], "DataImpulse")
        self.assertEqual(px["username"], "user_x__cr.us;sessid.abcd9999;sessttl.30")
        self.assertEqual(px["session_id"], "abcd9999")
        # Does not re-rotate an already-sticky credential
        px2 = format_dataimpulse_sticky_config(px["server"], px["username"], px["password"])
        self.assertEqual(px2["username"], px["username"])

        self.assertEqual(classify_asn_hint("AS6079 RCN", "US", "US"), "RESIDENTIAL_ISP_OK")
        self.assertIn("TRANSIT_OR_DATACENTER_ASN", classify_asn_hint("AS3356 Level 3 Parent, LLC", "US", "US"))
        self.assertIn("GEO_MISMATCH", classify_asn_hint("AS6079 RCN", "DE", "US"))

    def test_dataimpulse_auth_probe_and_407_classification(self) -> None:
        expected_auth = "Basic " + base64.b64encode(b"diuser__cr.us;sessid.aa11bb22;sessttl.30:dipass").decode("ascii")

        class MockDIProxy(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.headers.get("Proxy-Authorization") != expected_auth:
                    self.send_response(407)
                    self.send_header("Proxy-Authenticate", 'Basic realm="MockDI"')
                    self.end_headers()
                    self.wfile.write(b"Proxy Authentication Required")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({
                    "ip": "95.164.111.62",
                    "country": "US",
                    "region": "New York",
                    "city": "New York City",
                    "org": "AS53856 NJ IX",
                    "timezone": "America/New_York",
                }).encode("utf-8"))

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockDIProxy)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            cfg = TikTokSharedConfig(
                proxy_server=f"http://127.0.0.1:{srv.server_port}",
                proxy_host="127.0.0.1",
                proxy_port=srv.server_port,
                proxy_user="diuser",
                proxy_pass="dipass",
                proxy_timeout_sec=3.0,
                proxy_max_retries=0,
            )
            mgr = DataImpulseProxyManager(cfg)
            px_ok = format_dataimpulse_sticky_config(cfg.proxy_server, "diuser__cr.us;sessid.aa11bb22;sessttl.30", "dipass", session_id="aa11bb22")
            rep_ok = mgr.probe_connection(proxy_cfg=px_ok, ipinfo_url="http://mock-target.example/json")
            self.assertTrue(rep_ok.connected)
            self.assertTrue(rep_ok.auth_ok)
            self.assertEqual(rep_ok.exit_ip, "95.164.111.62")
            self.assertEqual(rep_ok.quota_status, "OK")
            self.assertEqual(telemetry.exit_ip_history, ["95.164.111.62"])

            px_bad = format_dataimpulse_sticky_config(cfg.proxy_server, "wronguser", "wrongpass")
            rep_bad = mgr.probe_connection(proxy_cfg=px_bad, ipinfo_url="http://mock-target.example/json")
            self.assertFalse(rep_bad.connected)
            self.assertFalse(rep_bad.auth_ok)
            self.assertEqual(rep_bad.error_category, "AUTH_FAILED_407")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_proxy_timeout_and_dns_classification(self) -> None:
        class SlowProxy(BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(0.8)
                try:
                    self.send_response(200)
                    self.end_headers()
                except Exception:
                    pass

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), SlowProxy)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            cfg = TikTokSharedConfig(
                proxy_server=f"http://127.0.0.1:{srv.server_port}",
                proxy_host="127.0.0.1",
                proxy_port=srv.server_port,
                proxy_user="u",
                proxy_pass="p",
                proxy_timeout_sec=0.15,
                proxy_max_retries=1,
            )
            mgr = DataImpulseProxyManager(cfg)
            rep = mgr.probe_connection(ipinfo_url="http://mock-target.example/json", sleep_fn=lambda _: None)
            self.assertFalse(rep.connected)
            self.assertEqual(rep.error_category, "TIMEOUT")
        finally:
            srv.shutdown()
            srv.server_close()

        with patch("proxy_manager.socket.getaddrinfo", side_effect=socket.gaierror("bad host")):
            cfg_dns = TikTokSharedConfig(proxy_server="http://invalid.example:823", proxy_host="invalid.example", proxy_port=823, proxy_user="u", proxy_pass="p")
            rep_dns = DataImpulseProxyManager(cfg_dns).probe_connection()
            self.assertFalse(rep_dns.dns_ok)
            self.assertEqual(rep_dns.error_category, "DNS_FAILED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
