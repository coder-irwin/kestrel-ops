#!/usr/bin/env python3
"""Shared DataImpulse Proxy Validation & Secret Redaction Layer.

Strict rules:
  - DataImpulse is the only supported residential proxy provider.
  - Never returns plaintext credentials, passwords, cookies, or OTPs.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import secrets
import time
from typing import Any, Dict, Optional
import urllib.error
import urllib.parse
import urllib.request

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent


def redact_proxy_url(proxy_url: str) -> str:
    """Masks embedded username:password credentials inside a proxy URL."""
    raw = (proxy_url or "").strip()
    if not raw:
        return "Not configured"
    if "://" not in raw:
        raw = f"http://{raw}"
    try:
        parsed = urllib.parse.urlparse(raw)
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        if parsed.username:
            user_preview = parsed.username[:4] + "***" if len(parsed.username) > 4 else "***"
            return f"{parsed.scheme}://{user_preview}@{host}{port}"
        return f"{parsed.scheme}://{host}{port}"
    except Exception:
        return "Configured (masked)"


def mask_contact(value: str) -> str:
    """Masks emails or phone numbers for safe telemetry display."""
    raw = (value or "").strip()
    if not raw:
        return "-"
    if "@" in raw:
        local, domain = raw.split("@", 1)
        if len(local) <= 2:
            return f"{local[:1]}***@{domain}"
        return f"{local[:2]}***{local[-1:]}@{domain}"
    if len(raw) <= 4:
        return "***"
    return f"***{raw[-4:]}"


def sanitize_account_record(rec: Dict[str, Any], platform: str) -> Dict[str, Any]:
    """Strips passwords, email_password, OTP, and tokens from stored records."""
    contact_raw = rec.get("email") or rec.get("destination_masked") or rec.get("phone") or ""
    contact_masked = contact_raw if "***" in str(contact_raw) else mask_contact(str(contact_raw))
    net = rec.get("network") or {}
    br = rec.get("browser") or {}
    return {
        "platform": platform,
        "timestamp": rec.get("created_at") or rec.get("timestamp") or rec.get("updated_at") or "",
        "mode": rec.get("mode", "standard"),
        "username": rec.get("username", "-"),
        "contact_masked": contact_masked,
        "status": rec.get("status", "UNKNOWN"),
        "outcome": rec.get("outcome") or rec.get("details") or "",
        "browser": br.get("engine") or rec.get("browser") or "-",
        "exit_ip": net.get("exit_ip") or rec.get("exit_ip") or "-",
    }


def validate_dataimpulse_proxy(proxy_url: str, country: str = "us", timeout_sec: float = 8.0) -> Dict[str, Any]:
    """Validates syntax and live HTTP egress via DataImpulse gateway cleanly."""
    raw = (proxy_url or "").strip()
    if not raw:
        return {
            "connected": False,
            "provider": "DataImpulse",
            "status": "unconfigured",
            "message": "No DataImpulse proxy URL configured.",
            "proxy_masked": "Not configured",
        }

    # Support host:port:user:pass as well as URL syntax
    parts = raw.split(":")
    if len(parts) == 4 and "://" not in raw:
        host, port_s, user, pwd = parts
        raw = f"http://{user}:{pwd}@{host}:{port_s}"
    elif "://" not in raw:
        raw = f"http://{raw}"

    parsed = urllib.parse.urlparse(raw)
    host = (parsed.hostname or "").lower()
    if "dataimpulse.com" not in host:
        return {
            "connected": False,
            "provider": "Unsupported",
            "status": "error",
            "message": "Only DataImpulse gateways (*.dataimpulse.com) are supported in Unified Control Plane.",
            "proxy_masked": redact_proxy_url(raw),
        }

    username = parsed.username or ""
    password = parsed.password or ""
    sid = secrets.token_hex(4)
    if username and "sessid." not in username:
        if "__" not in username and country:
            username = f"{username}__cr.{country.lower()}"
        username = f"{username};sessid.{sid}"

    port_part = f":{parsed.port}" if parsed.port else ""
    server_only = f"{parsed.scheme}://{parsed.hostname}{port_part}"
    auth_url = f"{parsed.scheme}://{username}:{password}@{parsed.hostname}{port_part}" if username else server_only

    handler = urllib.request.ProxyHandler({"http": auth_url, "https": auth_url})
    opener = urllib.request.build_opener(handler)
    req = urllib.request.Request("http://api.ipify.org?format=json", headers={"User-Agent": "KestrelOps/1.0"})
    if username and password:
        token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("utf-8")
        req.add_header("Proxy-Authorization", f"Basic {token}")

    t0 = time.time()
    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            latency_ms = round((time.time() - t0) * 1000, 1)
            return {
                "connected": True,
                "provider": "DataImpulse",
                "status": "online",
                "exit_ip": payload.get("ip", "unknown"),
                "sticky_session_id": sid,
                "latency_ms": latency_ms,
                "proxy_masked": redact_proxy_url(server_only),
                "message": f"DataImpulse verified. Exit IP {payload.get('ip')} ({latency_ms}ms)",
            }
    except urllib.error.HTTPError as exc:
        err_msg = (
            "Proxy Authentication Required (HTTP 407). Verify DataImpulse credentials or traffic quota."
            if exc.code == 407
            else f"Proxy HTTP {exc.code}: {exc.reason}"
        )
        return {
            "connected": False,
            "provider": "DataImpulse",
            "status": "error",
            "error_code": exc.code,
            "proxy_masked": redact_proxy_url(server_only),
            "message": err_msg,
        }
    except Exception as exc:
        return {
            "connected": False,
            "provider": "DataImpulse",
            "status": "error",
            "proxy_masked": redact_proxy_url(server_only),
            "message": f"DataImpulse probe failed: {exc}",
        }
