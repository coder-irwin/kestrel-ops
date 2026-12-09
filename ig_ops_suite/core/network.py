#!/usr/bin/env python3
"""Network & Residential Proxy Manager for Kestrel Ops Suite.

Provides:
  - Explicit proxy URL & authentication validation.
  - DNS resolution pre-flight diagnostics.
  - Timeout, SSL, auth, and bandwidth-exhaustion error classification.
  - Session persistence via DataImpulse sticky session identifiers (without rotating to evade limits).
  - Centralized telemetry & quota notification integration.
  - IP health diagnostic reporting.
"""

from __future__ import annotations

import json
import random
import secrets
import socket
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request

from core.config import config
from core.logger import get_logger
from core.notifier import proxy_quota_mgr
from core.rate_limiter import RateLimitConfig, rate_limiter
from core.telemetry import telemetry

logger = get_logger("network")

# Sync rate limiter defaults from loaded environment configuration
rate_limiter.update_settings(
    RateLimitConfig(
        max_concurrency=config.rate_limit_max_concurrency,
        max_retries=config.rate_limit_retry_max,
        base_backoff_sec=config.rate_limit_base_backoff_sec,
        max_backoff_sec=config.rate_limit_max_backoff_sec,
        circuit_failure_threshold=config.rate_limit_circuit_threshold,
        circuit_reset_sec=config.rate_limit_circuit_reset_sec,
        account_quota_per_min=config.rate_limit_account_per_min,
        endpoint_quota_per_min=config.rate_limit_endpoint_per_min,
        cache_ttl_sec=config.rate_limit_cache_ttl_sec,
    )
)


def classify_proxy_error(err_str: Optional[str]) -> str:
    """Categorizes proxy connection/HTTP errors for structured telemetry and diagnostics."""
    if not err_str:
        return "NONE"
    up = err_str.upper()
    if "PROXY AUTHENTICATION REQUIRED" in up or "PROXY AUTH" in up or "AUTH_FAILED" in up:
        return "AUTH_FAILED"
    if proxy_quota_mgr.is_exhaustion_error(err_str):
        return "TRAFFIC_EXHAUSTED"
    if "407" in up or "AUTHENTICATION" in up:
        return "AUTH_FAILED"
    if any(k in up for k in ("NODENAME NOR SERVNAME", "NAME OR SERVICE NOT KNOWN", "GETADDRINFO FAILED", "DNS")):
        return "DNS_FAILED"
    if "TIMED OUT" in up or "TIMEOUT" in up:
        return "TIMEOUT"
    if "SSL" in up or "UNEXPECTED_EOF" in up or "HANDSHAKE" in up:
        return "SSL_ERROR"
    if "CONNECTION REFUSED" in up or "WINERROR 10061" in up:
        return "CONNECTION_REFUSED"
    return "UNKNOWN"


def diagnose_dns(hostname: str, port: int = 80) -> Tuple[bool, List[str], Optional[str]]:
    """Verifies DNS resolution for a hostname cleanly."""
    if not hostname:
        return False, [], "Empty hostname"
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        ips: List[str] = []
        for info in infos:
            ip = str(info[4][0])
            if ip not in ips:
                ips.append(ip)
        return bool(ips), ips, None
    except socket.gaierror as e:
        return False, [], f"DNS resolution failed for {hostname}: {e}"
    except Exception as e:
        return False, [], f"DNS lookup error for {hostname}: {e}"


def build_session_proxy(
    proxy_url: str,
    session_id: Optional[str] = None,
    sticky: Optional[bool] = None,
    country: Optional[str] = None,
) -> str:
    """Derives a sticky session proxy URL for DataImpulse so one session keeps 1 consistent IP."""
    if not proxy_url:
        return proxy_url
    use_sticky = config.proxy_sticky if sticky is None else sticky
    if not use_sticky:
        return proxy_url
    try:
        parsed = urllib.parse.urlparse(proxy_url)
        host = (parsed.hostname or "").lower()
        if "dataimpulse.com" not in host or not parsed.username:
            return proxy_url

        username = parsed.username
        if "sessid." in username or "sessttl." in username:
            return proxy_url

        sid = session_id or secrets.token_hex(4)
        cr = (country if country is not None else config.proxy_country).strip().lower()
        if "__" not in username and cr:
            username = f"{username}__cr.{cr}"
        username = f"{username};sessid.{sid}"

        password = parsed.password or ""
        port = f":{parsed.port}" if parsed.port else ""
        auth = f"{username}:{password}@" if password else f"{username}@"
        return f"{parsed.scheme}://{auth}{parsed.hostname}{port}"
    except Exception:
        return proxy_url


class NetworkValidator:
    """Explicit residential network and proxy diagnostic manager."""

    def __init__(self, proxy_url: Optional[str] = None):
        self.proxy_url = proxy_url if proxy_url is not None else config.proxy_url
        self._cache_lock = threading.Lock()
        self._last_result: Optional[Dict[str, Any]] = None
        self._last_check_ts: float = 0.0
        self._session_registry: Dict[str, Dict[str, Any]] = {}

    def register_session_ip(self, session_id: str, exit_ip: str = "") -> None:
        """Records active sticky session metadata for diagnostics."""
        with self._cache_lock:
            self._session_registry[session_id] = {
                "session_id": session_id,
                "exit_ip": exit_ip,
                "created_at": time.time(),
            }

    def get_active_sessions(self) -> Dict[str, Dict[str, Any]]:
        with self._cache_lock:
            return dict(self._session_registry)

    def parse_proxy(self) -> Tuple[bool, str, Optional[Dict[str, str]]]:
        """Parses and validates proxy URL syntax, port bounds, and auth fields."""
        if not self.proxy_url:
            return True, "Direct Connection (No proxy configured)", None

        try:
            parsed = urllib.parse.urlparse(self.proxy_url)
            if not parsed.scheme or not parsed.hostname:
                return False, f"Invalid proxy URL format: {self.proxy_url}", None

            if parsed.scheme.lower() not in ("http", "https", "socks5"):
                return False, f"Unsupported proxy scheme: {parsed.scheme}. Must be http, https, or socks5.", None

            try:
                port = parsed.port or 80
            except ValueError:
                return False, f"Invalid proxy port in URL: {self.proxy_url}", None

            if not (1 <= port <= 65535):
                return False, f"Proxy port out of range: {port}", None

            server = f"{parsed.scheme}://{parsed.hostname}:{port}"
            creds = {
                "server": server,
                "hostname": parsed.hostname,
                "port": str(port),
                "username": parsed.username or "",
                "password": parsed.password or "",
            }
            return True, "Proxy parsed successfully", creds
        except Exception as e:
            return False, f"Proxy parsing error: {e}", None

    def check_connectivity(
        self,
        timeout_sec: Optional[int] = None,
        use_cache: bool = False,
        cache_ttl_sec: int = 20,
        max_retries: Optional[int] = None,
        check_url: str = "https://api.ipify.org?format=json",
    ) -> Dict[str, Any]:
        """Tests end-to-end network connectivity through proxy or direct with DNS, timeout & telemetry."""
        t_sec = timeout_sec if timeout_sec is not None else config.proxy_connect_timeout_sec
        retries = max_retries if max_retries is not None else config.proxy_max_retries

        if use_cache:
            with self._cache_lock:
                if self._last_result and (time.time() - self._last_check_ts) < cache_ttl_sec:
                    telemetry.record_request(True, status_code=200, latency_ms=0.0, endpoint="proxy_check", from_cache=True)
                    return dict(self._last_result)

        if not self.proxy_url:
            try:
                start = time.time()
                req = urllib.request.Request(
                    "https://www.google.com/generate_204",
                    headers={"User-Agent": "KestrelIGSuite/2.0"},
                )
                direct_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with direct_opener.open(req, timeout=t_sec):
                    latency_ms = round((time.time() - start) * 1000, 1)
                    telemetry.record_request(True, status_code=204, latency_ms=latency_ms, endpoint="direct_check")
                    return {
                        "status": "online",
                        "label": "Direct Connection Online",
                        "is_proxy": False,
                        "latency_ms": latency_ms,
                        "error": None,
                        "error_category": "NONE",
                    }
            except Exception as e:
                err_str = str(e)
                logger.error("Direct connection check failed: %s", err_str)
                telemetry.record_request(False, endpoint="direct_check")
                return {
                    "status": "error",
                    "label": "NETWORK CONFIGURATION ERROR",
                    "is_proxy": False,
                    "latency_ms": None,
                    "error": err_str,
                    "error_category": classify_proxy_error(err_str),
                }

        # Validate proxy syntax
        valid, msg, creds = self.parse_proxy()
        if not valid or not creds:
            logger.error("Proxy syntax validation failed: %s", msg)
            telemetry.record_proxy_failure(msg)
            return {
                "status": "error",
                "label": "NETWORK CONFIGURATION ERROR",
                "is_proxy": True,
                "error": msg,
                "error_category": "CONFIG_INVALID",
            }

        # Pre-flight DNS diagnostic
        dns_ok, resolved_ips, dns_err = diagnose_dns(creds["hostname"], int(creds["port"]))
        if not dns_ok:
            logger.error("Proxy DNS failure for %s: %s", creds["hostname"], dns_err)
            telemetry.record_proxy_failure(dns_err or "DNS failure")
            telemetry.record_request(False, endpoint="proxy_dns")
            res = {
                "status": "error",
                "label": "NETWORK CONFIGURATION ERROR",
                "is_proxy": True,
                "error": dns_err,
                "error_category": "DNS_FAILED",
                "dns_resolved_ips": [],
            }
            processed = proxy_quota_mgr.process_network_check(res)
            return processed

        # Test proxy connectivity with bounded transient retry (never retry quota/auth failures)
        last_err_str = ""
        last_category = "UNKNOWN"
        for attempt in range(retries + 1):
            start = time.time()
            try:
                proxy_handler = urllib.request.ProxyHandler({
                    "http": self.proxy_url,
                    "https": self.proxy_url,
                })
                opener = urllib.request.build_opener(proxy_handler)
                req = urllib.request.Request(
                    check_url,
                    headers={"User-Agent": "KestrelIGSuite/2.0"},
                )
                with opener.open(req, timeout=t_sec) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    data = json.loads(raw)
                    latency_ms = round((time.time() - start) * 1000, 1)
                    exit_ip = data.get("ip", "Unknown")
                    logger.info("Proxy connectivity verified via %s. Latency: %sms", exit_ip, latency_ms)
                    telemetry.record_request(True, status_code=200, latency_ms=latency_ms, endpoint="proxy_check")
                    res = {
                        "status": "online",
                        "label": "Proxy Verified",
                        "is_proxy": True,
                        "exit_ip": exit_ip,
                        "latency_ms": latency_ms,
                        "error": None,
                        "error_category": "NONE",
                        "dns_resolved_ips": resolved_ips,
                    }
                    processed = proxy_quota_mgr.process_network_check(res)
                    with self._cache_lock:
                        self._last_result = dict(processed)
                        self._last_check_ts = time.time()
                    return processed
            except urllib.error.HTTPError as he:
                latency_ms = round((time.time() - start) * 1000, 1)
                last_err_str = f"HTTP Error {he.code}: {he.reason}"
                he.close()
                last_category = classify_proxy_error(last_err_str)
                telemetry.record_request(False, status_code=he.code, latency_ms=latency_ms, endpoint="proxy_check")
                if last_category in ("TRAFFIC_EXHAUSTED", "AUTH_FAILED"):
                    break
            except Exception as e:
                latency_ms = round((time.time() - start) * 1000, 1)
                last_err_str = str(e)
                last_category = classify_proxy_error(last_err_str)
                telemetry.record_request(False, latency_ms=latency_ms, endpoint="proxy_check")
                if last_category in ("TRAFFIC_EXHAUSTED", "AUTH_FAILED"):
                    break

            if attempt < retries:
                telemetry.record_retry(f"proxy_check ({last_category}): {last_err_str}")
                logger.debug("Transient proxy check error (%s), retrying (%d/%d): %s", last_category, attempt + 1, retries, last_err_str)
                time.sleep(0.35 + random.uniform(0.0, 0.25))

        logger.error("Proxy connectivity check failed [%s] for %s: %s", last_category, creds["server"], last_err_str)
        telemetry.record_proxy_failure(f"[{last_category}] {last_err_str}")
        label = "NETWORK CONFIGURATION ERROR"
        if last_category == "TRAFFIC_EXHAUSTED":
            label = "PROXY BANDWIDTH EXHAUSTED (TOP UP REQUIRED)"
        elif last_category == "AUTH_FAILED":
            label = "PROXY AUTHENTICATION FAILED"

        res = {
            "status": "error",
            "label": label,
            "is_proxy": True,
            "error": f"Failed connecting through proxy: {last_err_str}",
            "error_category": last_category,
            "dns_resolved_ips": resolved_ips,
        }
        processed = proxy_quota_mgr.process_network_check(res)
        with self._cache_lock:
            self._last_result = dict(processed)
            self._last_check_ts = time.time()
        return processed

    def diagnose_ip_health(self) -> Dict[str, Any]:
        """Runs a full residential proxy & IP health diagnostic report."""
        valid, msg, creds = self.parse_proxy()
        dns_info: Dict[str, Any] = {"ok": False, "ips": [], "error": None}
        if valid and creds and "hostname" in creds:
            dns_ok, ips, dns_err = diagnose_dns(creds["hostname"], int(creds["port"]))
            dns_info = {"ok": dns_ok, "ips": ips, "error": dns_err}

        conn = self.check_connectivity(use_cache=False)
        return {
            "proxy_configured": bool(self.proxy_url),
            "syntax_valid": valid,
            "syntax_message": msg,
            "sticky_enabled": config.proxy_sticky,
            "country": config.proxy_country,
            "dns": dns_info,
            "connectivity": conn,
            "quota": proxy_quota_mgr.get_status(),
            "active_sessions": self.get_active_sessions(),
            "telemetry": {
                "proxy_connection_failures": telemetry.proxy_connection_failures,
                "avg_response_latency_ms": telemetry.get_summary()["avg_response_latency_ms"],
            },
        }


# Global network validator instance
network_validator = NetworkValidator()
