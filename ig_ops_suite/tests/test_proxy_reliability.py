#!/usr/bin/env python3
"""Tests for Residential Proxy Reliability: Auth, Connectivity, DNS, Timeouts & Sticky Session Persistence."""

from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.network import NetworkValidator, build_session_proxy, classify_proxy_error, diagnose_dns
from core.telemetry import telemetry


class ProxyReliabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        telemetry.reset()

    def test_proxy_syntax_validation_and_error_classification(self) -> None:
        nv_ok = NetworkValidator("http://user1:pass1@127.0.0.1:8080")
        ok, _, creds = nv_ok.parse_proxy()
        self.assertTrue(ok)
        self.assertEqual(creds["username"], "user1")
        self.assertEqual(creds["password"], "pass1")
        self.assertEqual(creds["port"], "8080")

        nv_bad = NetworkValidator("ftp://badhost:99999")
        ok_bad, msg_bad, creds_bad = nv_bad.parse_proxy()
        self.assertFalse(ok_bad)
        self.assertIsNone(creds_bad)
        self.assertIn("Unsupported proxy scheme", msg_bad)

        self.assertEqual(classify_proxy_error("HTTP Error 407: TRAFFIC_EXHAUSTED"), "TRAFFIC_EXHAUSTED")
        self.assertEqual(classify_proxy_error("HTTP Error 407: Proxy Authentication Required"), "AUTH_FAILED")
        self.assertEqual(classify_proxy_error("nodename nor servname provided, or not known"), "DNS_FAILED")
        self.assertEqual(classify_proxy_error("timed out waiting for gateway"), "TIMEOUT")

    def test_dns_resolution_diagnostics_success_and_failure(self) -> None:
        ok, ips, err = diagnose_dns("127.0.0.1", 80)
        self.assertTrue(ok)
        self.assertIn("127.0.0.1", ips)
        self.assertIsNone(err)

        with patch("core.network.socket.getaddrinfo", side_effect=socket.gaierror("DNS lookup failed")):
            nv = NetworkValidator("http://user:pass@nonexistent.invalid:823")
            res = nv.check_connectivity(timeout_sec=2, use_cache=False)
            self.assertEqual(res["status"], "error")
            self.assertEqual(res["error_category"], "DNS_FAILED")
            self.assertEqual(telemetry.proxy_connection_failures, 1)

    def test_proxy_auth_and_connectivity_via_local_mock_proxy(self) -> None:
        expected_auth = "Basic " + base64.b64encode(b"validuser:validpass").decode("ascii")

        class MockProxyHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                auth_hdr = self.headers.get("Proxy-Authorization", "")
                if auth_hdr != expected_auth:
                    self.send_response(407)
                    self.send_header("Proxy-Authenticate", 'Basic realm="MockProxy"')
                    self.end_headers()
                    self.wfile.write(b"Proxy Authentication Required")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ip": "203.0.113.42"}')

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockProxyHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # 1. Valid Proxy Credentials
            nv_valid = NetworkValidator(f"http://validuser:validpass@127.0.0.1:{srv.server_port}")
            ok_res = nv_valid.check_connectivity(
                timeout_sec=3,
                max_retries=0,
                check_url="http://mock-target.example/ip",
            )
            self.assertEqual(ok_res["status"], "online")
            self.assertEqual(ok_res["exit_ip"], "203.0.113.42")

            # 2. Invalid Proxy Credentials -> 407 AUTH_FAILED
            nv_invalid = NetworkValidator(f"http://wronguser:wrongpass@127.0.0.1:{srv.server_port}")
            bad_res = nv_invalid.check_connectivity(
                timeout_sec=3,
                max_retries=1,
                check_url="http://mock-target.example/ip",
            )
            self.assertEqual(bad_res["status"], "error")
            self.assertEqual(bad_res["error_category"], "AUTH_FAILED")
            self.assertIn("AUTHENTICATION FAILED", bad_res["label"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_proxy_timeout_handling_and_bounded_retries(self) -> None:
        req_hits = {"n": 0}

        class SlowProxyHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                req_hits["n"] += 1
                time.sleep(1.2)
                try:
                    self.send_response(200)
                    self.end_headers()
                except Exception:
                    pass

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), SlowProxyHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            nv = NetworkValidator(f"http://u:p@127.0.0.1:{srv.server_port}")
            res = nv.check_connectivity(
                timeout_sec=0.2,  # shorter than 1.2s handler delay
                max_retries=1,
                check_url="http://mock-target.example/slow",
            )
            self.assertEqual(res["status"], "error")
            self.assertEqual(res["error_category"], "TIMEOUT")
            self.assertEqual(req_hits["n"], 2)  # initial + 1 retry
            self.assertEqual(telemetry.retry_attempts, 1)
            self.assertEqual(telemetry.proxy_connection_failures, 1)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_sticky_session_persistence_and_ip_diagnostics(self) -> None:
        base_proxy = "http://acct123:secret@gw.dataimpulse.com:823"
        pinned = build_session_proxy(base_proxy, session_id="ab12cd34", sticky=True, country="us")
        self.assertIn("acct123__cr.us;sessid.ab12cd34:secret@gw.dataimpulse.com:823", pinned)
        # Preserves existing sessid instead of rotating
        self.assertEqual(build_session_proxy(pinned, session_id="other999", sticky=True), pinned)

        nv = NetworkValidator("")
        nv.register_session_ip("ab12cd34", "198.51.100.77")
        sessions = nv.get_active_sessions()
        self.assertIn("ab12cd34", sessions)
        self.assertEqual(sessions["ab12cd34"]["exit_ip"], "198.51.100.77")


if __name__ == "__main__":
    unittest.main(verbosity=2)
