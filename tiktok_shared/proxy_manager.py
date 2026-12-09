#!/usr/bin/env python3
"""DataImpulse-Only Residential Proxy Manager & Diagnostics (`tiktok_shared`).

Enforces:
  - DataImpulse as the sole proxy provider.
  - Centralized credential & sticky-session formatting (;sessid.<id>;sessttl.<ttl>).
  - Pre-flight DNS resolution, connection latency, SSL/auth/timeout/quota classification.
  - Exit-IP change & ASN/ISP diagnostic tracking (never rotates IPs to bypass limits).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import random
import secrets
import socket
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request

try:
    from .config import TikTokSharedConfig, shared_config
    from .error_classifier import classify_proxy_error
    from .structured_logger import sanitize_text, structured_logger
    from .telemetry import telemetry
except ImportError:
    from config import TikTokSharedConfig, shared_config
    from error_classifier import classify_proxy_error
    from structured_logger import sanitize_text, structured_logger
    from telemetry import telemetry

NON_RESIDENTIAL_ASN_HINTS = (
    "level 3",
    "lumen",
    "cogent",
    "hurricane electric",
    "digitalocean",
    "amazon",
    "aws",
    "google cloud",
    "microsoft",
    "azure",
    "oracle",
    "linode",
    "akamai",
    "vultr",
    "hetzner",
    "ovh",
    "m247",
)


@dataclass
class ProxyDiagnosticReport:
    provider: str
    configured: bool
    dns_ok: bool
    dns_ips: List[str]
    auth_ok: bool
    connected: bool
    sticky_session_id: Optional[str]
    exit_ip: Optional[str]
    country: Optional[str]
    region: Optional[str]
    city: Optional[str]
    org_asn: Optional[str]
    timezone: Optional[str]
    asn_classification: str
    latency_ms: Optional[float]
    quota_status: str
    error_category: str
    error_detail: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def diagnose_dns(hostname: str, port: int = 823) -> Tuple[bool, List[str], Optional[str]]:
    if not hostname:
        return False, [], "Empty proxy hostname"
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        ips: List[str] = []
        for entry in infos:
            ip = str(entry[4][0])
            if ip not in ips:
                ips.append(ip)
        return bool(ips), ips, None
    except socket.gaierror as exc:
        return False, [], f"DNS resolution failed for {hostname}: {exc}"
    except Exception as exc:
        return False, [], f"DNS lookup error for {hostname}: {exc}"


def format_dataimpulse_sticky_config(
    server: str,
    username: str,
    password: str,
    session_id: Optional[str] = None,
    country: str = "us",
    ttl_minutes: int = 30,
) -> Dict[str, Any]:
    """Formats a DataImpulse endpoint cleanly with a documented sticky session token."""
    clean_srv = (server or "").strip()
    if clean_srv and "://" not in clean_srv:
        clean_srv = f"http://{clean_srv}"
    parsed = urllib.parse.urlparse(clean_srv)
    host = parsed.hostname or ""
    port = parsed.port or 823
    scheme = parsed.scheme or "http"

    sid = session_id or secrets.token_hex(4)
    user = (username or "").strip()
    if user and "dataimpulse.com" in host.lower() and "sessid." not in user:
        if "__" not in user and country:
            user = f"{user}__cr.{country.lower()}"
        user = f"{user};sessid.{sid};sessttl.{ttl_minutes}"

    auth_url = f"{scheme}://{user}:{password}@{host}:{port}" if user else f"{scheme}://{host}:{port}"
    return {
        "provider": "DataImpulse",
        "server": f"{scheme}://{host}:{port}" if host else "",
        "hostname": host,
        "port": port,
        "username": user,
        "password": password,
        "session_id": sid,
        "auth_url": auth_url,
    }


def classify_asn_hint(org_asn: Optional[str], country: Optional[str], expected_country: str = "US") -> str:
    flags: List[str] = []
    if expected_country and country and country.upper() != expected_country.upper():
        flags.append(f"GEO_MISMATCH({country}!={expected_country})")
    org_l = (org_asn or "").lower()
    if any(h in org_l for h in NON_RESIDENTIAL_ASN_HINTS):
        flags.append("TRANSIT_OR_DATACENTER_ASN")
    return "WARN:" + ",".join(flags) if flags else "RESIDENTIAL_ISP_OK"


class DataImpulseProxyManager:
    """Manages DataImpulse connectivity, sticky session consistency, and usage/ASN diagnostics."""

    def __init__(self, cfg: Optional[TikTokSharedConfig] = None):
        self.cfg = cfg or shared_config

    def build_session_proxy(self, session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if not self.cfg.proxy_server or not self.cfg.proxy_user:
            return None
        return format_dataimpulse_sticky_config(
            server=self.cfg.proxy_server,
            username=self.cfg.proxy_user,
            password=self.cfg.proxy_pass,
            session_id=session_id,
            country=self.cfg.proxy_country,
            ttl_minutes=self.cfg.proxy_sticky_ttl_min,
        )

    def probe_connection(
        self,
        proxy_cfg: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
        ipinfo_url: str = "https://ipinfo.io/json",
        sleep_fn=time.sleep,
    ) -> ProxyDiagnosticReport:
        px = proxy_cfg or self.build_session_proxy(session_id=session_id)
        if not px or not px.get("hostname"):
            telemetry.record_proxy_check(False)
            return ProxyDiagnosticReport(
                provider="DataImpulse",
                configured=False,
                dns_ok=False,
                dns_ips=[],
                auth_ok=False,
                connected=False,
                sticky_session_id=None,
                exit_ip=None,
                country=None,
                region=None,
                city=None,
                org_asn=None,
                timezone=None,
                asn_classification="UNCONFIGURED",
                latency_ms=None,
                quota_status="UNKNOWN",
                error_category="NOT_CONFIGURED",
                error_detail="DataImpulse PROXY_SERVER / PROXY_USER not configured.",
            )

        dns_ok, dns_ips, dns_err = diagnose_dns(px["hostname"], int(px["port"]))
        if not dns_ok:
            telemetry.record_proxy_check(False)
            structured_logger.emit("proxy_dns_failed", level="ERROR", message=dns_err or "DNS error", host=px["hostname"])
            return ProxyDiagnosticReport(
                provider="DataImpulse",
                configured=True,
                dns_ok=False,
                dns_ips=[],
                auth_ok=False,
                connected=False,
                sticky_session_id=px.get("session_id"),
                exit_ip=None,
                country=None,
                region=None,
                city=None,
                org_asn=None,
                timezone=None,
                asn_classification="UNKNOWN",
                latency_ms=None,
                quota_status="UNKNOWN",
                error_category="DNS_FAILED",
                error_detail=dns_err,
            )

        handler = urllib.request.ProxyHandler({"http": px["auth_url"], "https": px["auth_url"]})
        opener = urllib.request.build_opener(handler)

        last_err = ""
        last_cat = "CONNECTION_ERROR"
        for attempt in range(self.cfg.proxy_max_retries + 1):
            t0 = time.time()
            try:
                req = urllib.request.Request(ipinfo_url, headers={"User-Agent": "TikTokSharedProxyDiag/1.0"})
                with opener.open(req, timeout=self.cfg.proxy_timeout_sec) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                latency_ms = round((time.time() - t0) * 1000, 1)
                exit_ip = data.get("ip")
                country = data.get("country")
                region = data.get("region")
                city = data.get("city")
                org_asn = data.get("org")
                tz = data.get("timezone")
                asn_cls = classify_asn_hint(org_asn, country, expected_country=self.cfg.proxy_country.upper())
                telemetry.record_proxy_check(True, exit_ip=exit_ip)
                rep = ProxyDiagnosticReport(
                    provider="DataImpulse",
                    configured=True,
                    dns_ok=True,
                    dns_ips=dns_ips,
                    auth_ok=True,
                    connected=True,
                    sticky_session_id=px.get("session_id"),
                    exit_ip=exit_ip,
                    country=country,
                    region=region,
                    city=city,
                    org_asn=org_asn,
                    timezone=tz,
                    asn_classification=asn_cls,
                    latency_ms=latency_ms,
                    quota_status="OK",
                    error_category="NONE",
                    error_detail=None,
                )
                structured_logger.emit("proxy_probe_ok", level="INFO", message=f"DataImpulse ready ({exit_ip})", **rep.to_dict())
                return rep
            except urllib.error.HTTPError as he:
                last_err = f"HTTP Error {he.code}: {he.reason}"
                he.close()
                last_cat = classify_proxy_error(last_err)
                if last_cat in ("QUOTA_EXHAUSTED_402", "TRAFFIC_EXHAUSTED_407", "AUTH_FAILED_407"):
                    break
            except Exception as exc:
                last_err = sanitize_text(str(exc))
                last_cat = classify_proxy_error(last_err)
                if last_cat in ("QUOTA_EXHAUSTED_402", "TRAFFIC_EXHAUSTED_407", "AUTH_FAILED_407"):
                    break

            if attempt < self.cfg.proxy_max_retries:
                sleep_fn(round(0.4 * (2 ** attempt) + random.uniform(0.05, 0.2), 2))

        telemetry.record_proxy_check(False)
        quota_status = "EXHAUSTED" if "QUOTA" in last_cat or "TRAFFIC_EXHAUSTED" in last_cat else ("AUTH_ERROR" if "AUTH_FAILED" in last_cat else "UNKNOWN")
        structured_logger.emit(
            "proxy_probe_failed",
            level="ERROR",
            message=f"DataImpulse probe failed [{last_cat}]",
            error_category=last_cat,
            error_detail=last_err,
            quota_status=quota_status,
        )
        return ProxyDiagnosticReport(
            provider="DataImpulse",
            configured=True,
            dns_ok=True,
            dns_ips=dns_ips,
            auth_ok=last_cat != "AUTH_FAILED_407",
            connected=False,
            sticky_session_id=px.get("session_id"),
            exit_ip=None,
            country=None,
            region=None,
            city=None,
            org_asn=None,
            timezone=None,
            asn_classification="UNAVAILABLE",
            latency_ms=None,
            quota_status=quota_status,
            error_category=last_cat,
            error_detail=last_err,
        )
