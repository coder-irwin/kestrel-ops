#!/usr/bin/env python3
"""Centralized Structured JSONL & Rotating Text Logger with Secret/PII Redaction."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import threading
from typing import Any, Dict, Optional

try:
    from .config import shared_config
except ImportError:
    from config import shared_config

SENSITIVE_KEY_TOKENS = (
    "password",
    "passwd",
    "pwd",
    "otp",
    "verification_code",
    "cookie",
    "set-cookie",
    "token",
    "mstoken",
    "x-bogus",
    "x-gnarly",
    "x-dynosaur",
    "verifyfp",
    "authorization",
    "auth",
    "secret",
    "api_key",
    "device_id",
    "csrf",
    "ttwid",
    "sessionid",
    "passport_ticket",
    "x-tt-token",
    "open_id",
    "uid",
)

SAFE_RESPONSE_ALLOWLIST = frozenset({
    "error_code",
    "status_code",
    "http_status",
    "status",
    "message",
    "description",
    "reason",
    "error",
    "captcha",
    "captcha_visible",
    "verify",
    "verification_required",
    "verify_type",
    "next_step",
    "country_code",
    "region",
    "success",
    "retry_after",
    "retry_after_sec",
})

SAFE_CORRELATION_HEADERS = frozenset({
    "x-tt-logid",
    "x-tt-traceflag",
    "x-tt-store-region",
    "content-type",
    "retry-after",
})

SAFE_HAR_QUERY_KEYS = frozenset({
    "aid",
    "app_language",
    "app_name",
    "browser_language",
    "browser_name",
    "browser_platform",
    "channel",
    "device_platform",
    "os",
    "region",
    "tz_name",
    "user_is_login",
    "webcast_language",
    "lang",
})

SAFE_HAR_HEADERS = frozenset({
    *SAFE_CORRELATION_HEADERS,
    "host",
    "accept",
    "date",
    "server-timing",
    "access-control-allow-origin",
})

_PROXY_CREDS_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^:@/\s]+):([^@/\s]+)@")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
_QUERY_SECRET_RE = re.compile(
    r"((?:msToken|X-Bogus|X-Gnarly|X-Dynosaur|verifyFp|token|sessionid|ttwid|device_id|password|code|otp)=)([^&\s\"']+)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"(?<!\*)[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)")
_COOKIE_HDR_RE = re.compile(r"((?:set-)?cookie\s*[:=]\s*)([^\r\n;]+)", re.IGNORECASE)


def sanitize_url(url: Any) -> str:
    """Returns scheme://host[:port]/path with credentials, query strings, and fragments stripped."""
    if not url:
        return ""
    from urllib.parse import urlparse
    try:
        p = urlparse(str(url))
        if not p.scheme and not p.netloc:
            return str(url).split("?", 1)[0].split("#", 1)[0]
        host = p.hostname or ""
        port = f":{p.port}" if p.port else ""
        return f"{p.scheme}://{host}{port}{p.path or '/'}"
    except Exception:
        return str(url).split("?", 1)[0]


def sanitize_text(value: Any) -> str:
    """Scrubs proxy passwords, Bearer tokens, auth/cookie secrets, emails, and phone numbers."""
    if value is None:
        return ""
    s = str(value)
    s = _PROXY_CREDS_RE.sub(r"\1***:***@", s)
    s = _BEARER_RE.sub(r"\1***REDACTED***", s)
    s = _QUERY_SECRET_RE.sub(r"\1***REDACTED***", s)
    s = _COOKIE_HDR_RE.sub(r"\1***REDACTED***", s)
    s = _EMAIL_RE.sub("***@***", s)
    s = _PHONE_RE.sub("***PHONE***", s)
    return s


def mask_destination(dest: Optional[str]) -> str:
    """Masks phone numbers and email addresses for safe audit logs."""
    val = (dest or "").strip()
    if not val:
        return ""
    if "@" in val:
        local, domain = val.split("@", 1)
        prefix = local[:2] if len(local) >= 2 else "*"
        return f"{prefix}***@{domain}"
    digits = "".join(ch for ch in val if ch.isdigit())
    if len(digits) >= 4:
        return f"***{digits[-4:]}"
    return "***"


def sanitize_headers(headers: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Retains ONLY explicitly allowlisted non-sensitive correlation headers."""
    if not isinstance(headers, dict):
        return {}
    out: Dict[str, str] = {}
    for k, v in headers.items():
        kl = str(k).strip().lower()
        if kl in SAFE_CORRELATION_HEADERS and v is not None:
            out[kl] = sanitize_text(str(v))[:160]
    return out


def extract_redacted_schema(payload: Any, _depth: int = 0) -> Any:
    """Produces a nested JSON schema/allowlist summary stripping all unallowlisted values."""
    if _depth > 6:
        return "<MAX_DEPTH>"
    if isinstance(payload, dict):
        schema: Dict[str, Any] = {}
        for k, v in payload.items():
            kl = str(k).strip().lower()
            if any(tok in kl for tok in SENSITIVE_KEY_TOKENS) or kl in ("phone", "email", "mobile", "destination", "destination_raw"):
                schema[str(k)] = "***REDACTED***"
            elif isinstance(v, (dict, list)):
                schema[str(k)] = extract_redacted_schema(v, _depth + 1)
            elif kl in SAFE_RESPONSE_ALLOWLIST:
                schema[str(k)] = sanitize_text(v)[:180] if isinstance(v, str) else v
            else:
                schema[str(k)] = f"<{type(v).__name__}:REDACTED_BY_ALLOWLIST>"
        return schema
    if isinstance(payload, list):
        return [extract_redacted_schema(item, _depth + 1) for item in payload[:5]]
    return f"<{type(payload).__name__}:REDACTED_BY_ALLOWLIST>"


def sanitize_metadata(obj: Any) -> Any:
    """Recursively redacts sensitive fields while preserving error diagnostics."""
    if isinstance(obj, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in ("error_code", "status_code", "http_status", "auth_ok"):
                cleaned[k] = sanitize_metadata(v)
            elif any(tok in kl for tok in SENSITIVE_KEY_TOKENS):
                cleaned[k] = "***REDACTED***"
            elif kl in ("phone", "email", "mobile", "destination", "destination_raw") and isinstance(v, str):
                cleaned[k] = mask_destination(v)
            else:
                cleaned[k] = sanitize_metadata(v)
        return cleaned
    if isinstance(obj, (list, tuple)):
        return [sanitize_metadata(item) for item in obj]
    if isinstance(obj, str):
        return sanitize_text(obj)
    return obj


class StructuredTelemetryLogger:
    """Thread-safe JSONL + rotating text logger emitting standardized telemetry events."""

    def __init__(self, log_dir: Optional[Path] = None, name: str = "tiktok_shared"):
        self.log_dir = Path(log_dir) if log_dir else shared_config.log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl_path = self.log_dir / "tiktok_shared_events.jsonl"
        self.text_path = self.log_dir / "tiktok_shared.log"
        self._lock = threading.Lock()

        self._logger = logging.getLogger(name)
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False
        if not self._logger.handlers:
            fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
            fh = RotatingFileHandler(self.text_path, maxBytes=3_000_000, backupCount=3, encoding="utf-8")
            fh.setFormatter(fmt)
            self._logger.addHandler(fh)

    def emit(self, event: str, level: str = "INFO", message: str = "", **metadata: Any) -> Dict[str, Any]:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level.upper(),
            "event": event,
            "message": sanitize_text(message),
            "metadata": sanitize_metadata(metadata),
        }
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            with open(self.jsonl_path, "a", encoding="utf-8") as jf:
                jf.write(line + "\n")
            log_fn = getattr(self._logger, level.lower(), self._logger.info)
            log_fn("[%s] %s | %s", event, record["message"], json.dumps(record["metadata"], ensure_ascii=False))
        return record


def sanitize_har_dict(har_data: Any) -> Dict[str, Any]:
    """Scrubs a Playwright HAR archive recursively, retaining only safe structural/correlation metadata."""
    if not isinstance(har_data, dict):
        return {"log": {"version": "1.2", "entries": []}}
    log = har_data.get("log") if isinstance(har_data.get("log"), dict) else {}
    clean_entries = []

    def _clean_headers(hdrs: Any) -> list[Dict[str, str]]:
        out = []
        if not isinstance(hdrs, list):
            return out
        for h in hdrs:
            if not isinstance(h, dict):
                continue
            name = str(h.get("name", "")).strip()
            nl = name.lower()
            if nl in SAFE_HAR_HEADERS:
                out.append({"name": name, "value": sanitize_text(str(h.get("value", "")))[:180]})
            elif nl in ("origin", "referer"):
                out.append({"name": name, "value": sanitize_url(h.get("value", ""))})
        return out

    def _clean_query(qs: Any) -> list[Dict[str, str]]:
        out = []
        if not isinstance(qs, list):
            return out
        for q in qs:
            if not isinstance(q, dict):
                continue
            k = str(q.get("name", ""))
            if k in SAFE_HAR_QUERY_KEYS:
                out.append({"name": k, "value": sanitize_text(str(q.get("value", "")))[:120]})
            else:
                out.append({"name": k, "value": "***REDACTED***"})
        return out

    for entry in (log.get("entries") or [])[:200]:
        if not isinstance(entry, dict):
            continue
        req = entry.get("request") if isinstance(entry.get("request"), dict) else {}
        resp = entry.get("response") if isinstance(entry.get("response"), dict) else {}
        clean_url = sanitize_url(req.get("url", ""))

        post_schema: Any = None
        post_data = req.get("postData") if isinstance(req.get("postData"), dict) else {}
        if post_data.get("text"):
            raw_pt = str(post_data["text"])
            try:
                post_schema = extract_redacted_schema(json.loads(raw_pt))
            except Exception:
                post_schema = {"raw_len": len(raw_pt), "redacted": True}

        resp_schema: Any = None
        content = resp.get("content") if isinstance(resp.get("content"), dict) else {}
        mime = str(content.get("mimeType", "")).lower()
        if "json" in mime and content.get("text"):
            try:
                resp_schema = extract_redacted_schema(json.loads(str(content["text"])))
            except Exception:
                resp_schema = {"redacted": True}

        clean_entries.append({
            "startedDateTime": entry.get("startedDateTime"),
            "time": entry.get("time"),
            "request": {
                "method": req.get("method"),
                "url": clean_url,
                "queryString": _clean_query(req.get("queryString")),
                "headers": _clean_headers(req.get("headers")),
                "cookies": [],
                "postDataSchema": post_schema,
            },
            "response": {
                "status": resp.get("status"),
                "statusText": resp.get("statusText"),
                "headers": _clean_headers(resp.get("headers")),
                "cookies": [],
                "content": {"mimeType": mime, "schema": resp_schema},
            },
        })

    return {
        "schema_version": "2.0.0",
        "redacted": True,
        "log": {
            "version": log.get("version", "1.2"),
            "entries": clean_entries,
        },
    }


def sanitize_har_file(raw_path: Path, clean_path: Path) -> Dict[str, Any]:
    """Reads a raw Playwright HAR file, writes a scrubbed HAR JSON file, and unlinks raw_path."""
    try:
        raw_obj = json.loads(Path(raw_path).read_text(encoding="utf-8", errors="replace"))
    except Exception:
        raw_obj = {}
    finally:
        try:
            Path(raw_path).unlink(missing_ok=True)
        except Exception:
            pass
    cleaned = sanitize_har_dict(raw_obj)
    clean_path = Path(clean_path)
    clean_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = clean_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")
    tmp.replace(clean_path)
    return cleaned


structured_logger = StructuredTelemetryLogger()
