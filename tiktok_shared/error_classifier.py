#!/usr/bin/env python3
"""Centralized Proxy, HTTP, and TikTok Verification Error Classifier."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional

DIAGNOSTIC_SCHEMA_VERSION = "2.0.0"

ERROR_TAXONOMY: Dict[str, Dict[str, Any]] = {
    "CLIENT_VALIDATION": {
        "severity": "MEDIUM",
        "source": "CLIENT",
        "retry_policy": "USER_ACTION_REQUIRED",
        "hard_stop": False,
        "recommended_action": "Correct missing or malformed input before submitting.",
    },
    "BROWSER_INITIALIZATION": {
        "severity": "HIGH",
        "source": "BROWSER",
        "retry_policy": "SAFE_INFRA_RETRY",
        "hard_stop": False,
        "recommended_action": "Inspect local Chrome/Chromium runtime availability and launch arguments.",
    },
    "BROWSER_DISCONNECTED": {
        "severity": "HIGH",
        "source": "BROWSER",
        "retry_policy": "NO_RETRY",
        "hard_stop": True,
        "recommended_action": "Clean up resources, mark session incomplete, and relaunch manually if needed.",
    },
    "NAVIGATION_TIMEOUT": {
        "severity": "MEDIUM",
        "source": "NETWORK",
        "retry_policy": "SAFE_INFRA_RETRY",
        "hard_stop": False,
        "recommended_action": "Apply bounded navigation retry only before form submission.",
    },
    "DNS_FAILURE": {
        "severity": "HIGH",
        "source": "NETWORK",
        "retry_policy": "SAFE_INFRA_RETRY",
        "hard_stop": False,
        "recommended_action": "Verify DNS resolution and DataImpulse gateway hostname.",
    },
    "PROXY_AUTH_FAILURE": {
        "severity": "CRITICAL",
        "source": "PROXY",
        "retry_policy": "NO_RETRY",
        "hard_stop": True,
        "recommended_action": "Verify DataImpulse credentials or account bandwidth quota.",
    },
    "PROXY_CONNECTION_FAILURE": {
        "severity": "HIGH",
        "source": "PROXY",
        "retry_policy": "SAFE_INFRA_RETRY",
        "hard_stop": False,
        "recommended_action": "Verify DataImpulse tunnel reachability and TLS connectivity.",
    },
    "HTTP_RATE_LIMIT": {
        "severity": "HIGH",
        "source": "PLATFORM",
        "retry_policy": "COOLDOWN_ONLY",
        "hard_stop": True,
        "recommended_action": "Honor Retry-After and enter persistent cooldown without retrying.",
    },
    "HTTP_FORBIDDEN": {
        "severity": "CRITICAL",
        "source": "PLATFORM",
        "retry_policy": "NO_RETRY",
        "hard_stop": True,
        "recommended_action": "Halt immediately; platform denied access.",
    },
    "PLATFORM_ATTEMPT_LIMIT": {
        "severity": "CRITICAL",
        "source": "PLATFORM",
        "retry_policy": "COOLDOWN_ONLY",
        "hard_stop": True,
        "recommended_action": "Immediate hard stop; wait out restriction cooldown before manual retry.",
    },
    "PLATFORM_APPLICATION_ERROR": {
        "severity": "CRITICAL",
        "source": "PLATFORM",
        "retry_policy": "NO_RETRY",
        "hard_stop": True,
        "recommended_action": "Immediate hard stop; inspect application error_code and correlation headers.",
    },
    "VERIFICATION_REQUIRED": {
        "severity": "LOW",
        "source": "PLATFORM",
        "retry_policy": "USER_ACTION_REQUIRED",
        "hard_stop": False,
        "recommended_action": "Await permitted user verification (OTP / confirmation step).",
    },
    "CAPTCHA_REQUIRED": {
        "severity": "MEDIUM",
        "source": "PLATFORM",
        "retry_policy": "USER_ACTION_REQUIRED",
        "hard_stop": True,
        "recommended_action": "Stop automated progression and hand off to permitted manual user interaction.",
    },
    "UNKNOWN_PLATFORM_ERROR": {
        "severity": "HIGH",
        "source": "PLATFORM",
        "retry_policy": "NO_RETRY",
        "hard_stop": True,
        "recommended_action": "Preserve sanitized diagnostics and halt without resubmission.",
    },
    "AUXILIARY_FAILURE": {
        "severity": "LOW",
        "source": "AUXILIARY",
        "retry_policy": "NO_RETRY",
        "hard_stop": False,
        "recommended_action": "Auxiliary telemetry/CORS/OPTIONS error isolated; do not attribute to signup decision.",
    },
}

_AUXILIARY_HOST_HINTS = (
    "mon16-",
    "libra16-",
    "abtest_config",
    "monitor_web",
    "monitor_browser",
    "slardar",
    "/service/2/",
)


@dataclass
class ClassifiedError:
    """Versioned structured failure classification returned across all repositories."""

    category: str
    severity: str
    source: str
    retry_policy: str
    hard_stop: bool
    recommended_action: str
    status_code: Optional[int] = None
    error_code: Optional[Any] = None
    detail: str = ""
    schema_version: str = DIAGNOSTIC_SCHEMA_VERSION

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def is_auxiliary_endpoint(url: Optional[str], method: Optional[str] = None) -> bool:
    """Identifies third-party telemetry, A/B config, or OPTIONS CORS preflights unrelated to /passport/."""
    low = (url or "").lower()
    if "/passport/" in low:
        return False
    if any(h in low for h in _AUXILIARY_HOST_HINTS):
        return True
    if (method or "").upper() == "OPTIONS" and "/signup" not in low:
        return True
    return False


def build_classified_error(
    category: str,
    *,
    status_code: Optional[int] = None,
    error_code: Optional[Any] = None,
    detail: str = "",
) -> ClassifiedError:
    meta = ERROR_TAXONOMY.get(category) or ERROR_TAXONOMY["UNKNOWN_PLATFORM_ERROR"]
    canon = category if category in ERROR_TAXONOMY else "UNKNOWN_PLATFORM_ERROR"
    return ClassifiedError(
        category=canon,
        severity=meta["severity"],
        source=meta["source"],
        retry_policy=meta["retry_policy"],
        hard_stop=meta["hard_stop"],
        recommended_action=meta["recommended_action"],
        status_code=status_code,
        error_code=error_code,
        detail=detail[:220],
    )

ATTEMPT_LIMIT_PHRASES = (
    "maximum number of attempts reached",
    "too many attempts",
    "try again later",
    "you've reached the maximum number of attempts",
    "service unavailable due to too many requests",
)

CAPTCHA_PHRASES = (
    "verify to continue",
    "drag the slider",
    "captcha",
    "select two objects",
)


def classify_proxy_error(err_text: Optional[str]) -> str:
    """Categorizes DataImpulse/network failures accurately."""
    if not err_text:
        return "NONE"
    up = err_text.upper()
    if "402" in up or "PAYMENT REQUIRED" in up:
        return "QUOTA_EXHAUSTED_402"
    if "TRAFFIC_EXHAUSTED" in up or "NO_USER" in up or "USER_BLOCKED" in up or "USER_RATE_LIMIT_EXCEEDED" in up:
        return "TRAFFIC_EXHAUSTED_407"
    if "PROXY AUTHENTICATION REQUIRED" in up or ("407" in up) or ("AUTH_FAILED" in up):
        return "AUTH_FAILED_407"
    if any(k in up for k in ("NODENAME NOR SERVNAME", "NAME OR SERVICE NOT KNOWN", "GETADDRINFO", "DNS")):
        return "DNS_FAILED"
    if "UNEXPECTED_EOF" in up or "EOF OCCURRED IN VIOLATION OF PROTOCOL" in up or "SSL" in up:
        return "SSL_EOF"
    if "TIMED OUT" in up or "TIMEOUT" in up:
        return "TIMEOUT"
    if "CONNECTION REFUSED" in up:
        return "CONNECTION_REFUSED"
    return "CONNECTION_ERROR"


def detect_attempt_limit_phrase(text: Optional[str]) -> Optional[str]:
    """Returns matched attempt-limit phrase if present in DOM or API JSON message."""
    if not text:
        return None
    low = text.lower()
    for phrase in ATTEMPT_LIMIT_PHRASES:
        if phrase in low:
            return phrase
    return None


def detect_captcha_phrase(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    low = text.lower()
    for phrase in CAPTCHA_PHRASES:
        if phrase in low:
            return phrase
    return None


def classify_verification_outcome(
    status_code: Optional[int],
    message_text: Optional[str] = None,
    error_code: Optional[Any] = None,
    client_validation_error: Optional[str] = None,
) -> str:
    """Classifies HTTP status + app payload into deterministic verification outcome classes."""
    if client_validation_error:
        return "CLIENT_VALIDATION_ERROR"
    if detect_attempt_limit_phrase(message_text):
        return "APP_ATTEMPT_LIMIT"
    if detect_captcha_phrase(message_text):
        return "CAPTCHA_REQUIRED"
    if status_code == 429:
        return "HTTP_429_RATE_LIMIT"
    if status_code == 403:
        return "HTTP_403_RESTRICTED"
    if status_code == 503:
        return "HTTP_503_TRANSIENT"
    if status_code is not None and 500 <= status_code < 600:
        return "HTTP_5XX_TRANSIENT"
    if error_code not in (None, 0, "0", ""):
        return "APP_REJECTED"
    if status_code is not None and 200 <= status_code < 400:
        return "HTTP_OK"
    return "UNKNOWN_ERROR"


DIAGNOSTIC_EVENT_CATEGORIES = (
    "NETWORK_ERROR",
    "PROXY_ERROR",
    "BROWSER_ERROR",
    "FORM_VALIDATION_ERROR",
    "HTTP_RATE_LIMIT",
    "HTTP_ACCESS_RESTRICTION",
    "APPLICATION_ERROR",
    "VERIFICATION_REJECTED",
    "VERIFICATION_RESTRICTED",
    "UNKNOWN",
)


def distinguish_error_origin(
    status_code: Optional[int],
    error_code: Optional[Any] = None,
    message_text: Optional[str] = None,
) -> str:
    """Distinguishes HTTP transport/protocol errors from 2xx application-level JSON errors."""
    if status_code is not None and status_code >= 400:
        return "HTTP_ERROR"
    if error_code not in (None, 0, "0", "") or detect_attempt_limit_phrase(message_text):
        return "APPLICATION_ERROR"
    return "OK"


def classify_failure(
    *,
    status_code: Optional[int] = None,
    error_code: Optional[Any] = None,
    message_text: Optional[str] = None,
    failure_reason: Optional[str] = None,
    endpoint: Optional[str] = None,
    method: Optional[str] = None,
    client_validation_error: Optional[str] = None,
    browser_init_error: bool = False,
    browser_disconnected: bool = False,
    navigation_timeout: bool = False,
    verification_required: bool = False,
    captcha_detected: bool = False,
) -> ClassifiedError:
    """Canonical classifier mapping infrastructure, proxy, browser, and platform events into the 14-category taxonomy."""
    if client_validation_error:
        return build_classified_error("CLIENT_VALIDATION", detail=client_validation_error)
    if browser_disconnected:
        return build_classified_error("BROWSER_DISCONNECTED", detail=failure_reason or "Browser disconnected")
    if browser_init_error:
        return build_classified_error("BROWSER_INITIALIZATION", detail=failure_reason or "Browser failed to initialize")
    if navigation_timeout:
        return build_classified_error("NAVIGATION_TIMEOUT", detail=failure_reason or "Navigation exceeded timeout")

    if endpoint and is_auxiliary_endpoint(endpoint, method=method) and (
        failure_reason or (status_code is not None and status_code >= 400)
    ):
        return build_classified_error(
            "AUXILIARY_FAILURE",
            status_code=status_code,
            detail=failure_reason or f"{method or 'REQ'} HTTP {status_code}",
        )

    if failure_reason:
        px = classify_proxy_error(failure_reason)
        if px == "DNS_FAILED":
            return build_classified_error("DNS_FAILURE", status_code=status_code, detail=failure_reason)
        if px in ("AUTH_FAILED_407", "TRAFFIC_EXHAUSTED_407", "QUOTA_EXHAUSTED_402"):
            return build_classified_error("PROXY_AUTH_FAILURE", status_code=status_code, detail=failure_reason)
        if px in ("TIMEOUT", "SSL_EOF", "CONNECTION_REFUSED", "CONNECTION_ERROR") or "ERR_PROXY" in failure_reason.upper():
            return build_classified_error("PROXY_CONNECTION_FAILURE", status_code=status_code, detail=failure_reason)
        if "TIMED OUT" in failure_reason.upper() or "TIMEOUT" in failure_reason.upper():
            return build_classified_error("NAVIGATION_TIMEOUT", status_code=status_code, detail=failure_reason)
        return build_classified_error("PROXY_CONNECTION_FAILURE", status_code=status_code, detail=failure_reason)

    if captcha_detected or detect_captcha_phrase(message_text):
        return build_classified_error("CAPTCHA_REQUIRED", status_code=status_code, error_code=error_code, detail=message_text or "")
    if detect_attempt_limit_phrase(message_text):
        return build_classified_error("PLATFORM_ATTEMPT_LIMIT", status_code=status_code, error_code=error_code, detail=message_text or "")
    if status_code == 407:
        return build_classified_error("PROXY_AUTH_FAILURE", status_code=407, detail=message_text or "Proxy Authentication Required")
    if status_code == 429:
        return build_classified_error("HTTP_RATE_LIMIT", status_code=429, error_code=error_code, detail=message_text or "")
    if status_code == 403:
        return build_classified_error("HTTP_FORBIDDEN", status_code=403, error_code=error_code, detail=message_text or "")
    if status_code is not None and status_code >= 500:
        return build_classified_error("PROXY_CONNECTION_FAILURE", status_code=status_code, error_code=error_code, detail=message_text or f"HTTP {status_code}")

    if error_code not in (None, 0, "0", ""):
        return build_classified_error("PLATFORM_APPLICATION_ERROR", status_code=status_code, error_code=error_code, detail=message_text or f"error_code={error_code}")
    if verification_required:
        return build_classified_error("VERIFICATION_REQUIRED", status_code=status_code, detail=message_text or "")
    return build_classified_error("UNKNOWN_PLATFORM_ERROR", status_code=status_code, error_code=error_code, detail=message_text or "")


def classify_diagnostic_event(
    *,
    status_code: Optional[int] = None,
    error_code: Optional[Any] = None,
    message_text: Optional[str] = None,
    failure_reason: Optional[str] = None,
    endpoint: Optional[str] = None,
    method: Optional[str] = None,
    is_proxy_error: bool = False,
    is_browser_error: bool = False,
    is_form_validation: bool = False,
) -> str:
    """Maps raw telemetry into diagnostic categories; never assumes HTTP 429 unless status_code == 429."""
    if is_browser_error:
        return "BROWSER_ERROR"
    if is_proxy_error or (failure_reason and "ERR_PROXY" in failure_reason.upper()):
        return "PROXY_ERROR"
    if endpoint and is_auxiliary_endpoint(endpoint, method=method) and (failure_reason or (status_code is not None and status_code >= 400)):
        return "AUXILIARY_FAILURE"
    if failure_reason:
        return "NETWORK_ERROR"
    if is_form_validation:
        return "FORM_VALIDATION_ERROR"

    if status_code == 429:
        return "HTTP_RATE_LIMIT"
    if status_code == 403:
        return "HTTP_ACCESS_RESTRICTION"
    if status_code is not None and status_code >= 500:
        return "NETWORK_ERROR"

    if detect_attempt_limit_phrase(message_text):
        return "VERIFICATION_RESTRICTED"
    if error_code not in (None, 0, "0", ""):
        low = (message_text or "").lower()
        if any(k in low for k in ("invalid", "incorrect", "expired", "rejected")):
            return "VERIFICATION_REJECTED"
        return "APPLICATION_ERROR"
    if status_code is not None and status_code >= 400:
        return "VERIFICATION_REJECTED"
    return "UNKNOWN"
