#!/usr/bin/env python3
"""Controlled Local Mock Email Verification Server for TikTok-like Signup Tests."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from typing import Dict


class MockEmailVerificationServer:
    """Thread-safe local HTTP server serving email signup UI + /passport/web/email/send_code/."""

    def __init__(self, mode: str = "ok", retry_after: str = "90"):
        self.mode = mode
        self.retry_after = retry_after
        self.post_calls = 0
        self.get_calls = 0
        self._server = None
        self._thread = None

    def start(self) -> str:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parent.get_calls += 1
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                html = """
                <html><body>
                  <input name="email" type="email" placeholder="Email address" />
                  <div id="status-msg"></div>
                  <button id="send-code" onclick="submitEmail()">Send code</button>
                  <script>
                    async function submitEmail() {
                      const r = await fetch('/passport/web/email/send_code/', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({email: document.querySelector('input[name=email]').value})
                      });
                      const d = await r.json();
                      document.getElementById('status-msg').innerText = (d.data && d.data.description) || d.message || 'ok';
                    }
                  </script>
                </body></html>
                """
                self.wfile.write(html.encode("utf-8"))

            def do_POST(self):
                parent.post_calls += 1
                mode = parent.mode
                if mode == "429_attempt_limit":
                    self.send_response(429)
                    self.send_header("Retry-After", parent.retry_after)
                    payload: Dict = {"data": {"error_code": 7, "description": "Maximum number of attempts reached. Try again later."}}
                elif mode == "200_app_attempt_limit":
                    self.send_response(200)
                    payload = {"message": "error", "data": {"error_code": 1109, "description": "Maximum number of attempts reached. Try again later."}}
                elif mode == "403_restricted":
                    self.send_response(403)
                    payload = {"data": {"error_code": 403, "description": "Access restricted."}}
                elif mode == "503_transient":
                    if parent.post_calls == 1:
                        self.send_response(503)
                        self.send_header("Retry-After", "0")
                        payload = {"message": "Service temporarily unavailable"}
                    else:
                        self.send_response(200)
                        payload = {"message": "success", "data": {"description": "Verification code sent"}}
                else:
                    self.send_response(200)
                    payload = {"message": "success", "data": {"description": "Verification code sent"}}

                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode("utf-8"))

            def log_message(self, format, *args):
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return f"http://127.0.0.1:{self._server.server_port}/signup/phone-or-email/email"

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
