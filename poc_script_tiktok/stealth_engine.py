#!/usr/bin/env python3
"""Supported Browser Configuration Compatibility Module (Legacy Stealth Removed).

All WebDriver concealment, User-Agent spoofing, WebGL/canvas overrides, fake
plugins, and timezone JS patching have been removed in Phase 2 standardization.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

SUPPORTED_ENGINES = ("chrome", "chromium")


def get_supported_browser_profile(
    engine: str = "chrome",
    locale: str = "en-US",
    timezone_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Returns clean, non-spoofed browser configuration metadata."""
    return {
        "engine": engine if engine in SUPPORTED_ENGINES else "chrome",
        "locale": locale,
        "timezone_id": timezone_id,
        "stealth_disabled": True,
    }


def generate_fingerprint_profile(_account_index: int = 1, timezone: Optional[str] = None) -> Dict[str, Any]:
    """Deprecated alias: returns non-spoofed supported profile metadata."""
    return get_supported_browser_profile(timezone_id=timezone)


def build_stealth_injection_script(_profile: Optional[Dict[str, Any]] = None) -> str:
    """Deprecated alias: returns empty script (fingerprint/WebDriver spoofing disabled)."""
    return ""
