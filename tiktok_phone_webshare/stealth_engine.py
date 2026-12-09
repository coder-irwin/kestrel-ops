#!/usr/bin/env python3
"""Supported Browser Profile Configuration Helper (Deprecated Stealth Shim).

Compliance Update:
  - Browser fingerprint spoofing, navigator.webdriver concealment, WebGL overrides,
    canvas noise injection, and outdated Chrome UA overrides have been REMOVED.
  - Only standard, supported Playwright context parameters (locale, timezone_id,
    viewport) are returned so browser headers and JS telemetry stay consistent.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


def get_supported_browser_options(
    locale: str = "en-US",
    timezone_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Returns supported Playwright context configuration without fingerprint spoofing."""
    opts: Dict[str, Any] = {
        "locale": locale,
        "viewport": {"width": 1280, "height": 900},
    }
    if timezone_id:
        opts["timezone_id"] = timezone_id
    return opts


# Deprecated backwards-compatible aliases returning non-spoofed defaults
def generate_stealth_profile(timezone_id: Optional[str] = None) -> Dict[str, Any]:
    return get_supported_browser_options(timezone_id=timezone_id)


def get_stealth_script(_profile: Optional[Dict[str, Any]] = None) -> str:
    """Returns empty string: JS anti-detection / webdriver concealment is intentionally disabled."""
    return ""
