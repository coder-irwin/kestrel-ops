"""Deprecated Stealth Shim (`instagram_phone_webshare`).

All WebDriver concealment, UA mismatch overrides, WebGL spoofing, and canvas noise
have been removed to comply with standardized supported Playwright execution.
"""

from __future__ import annotations

from typing import Any, Dict


def generate_stealth_profile() -> Dict[str, Any]:
    return {
        "stealth_disabled": True,
        "user_agent": "",
        "platform": "",
        "webgl_vendor": "",
        "webgl_renderer": "",
        "canvas_shift": 0,
    }


def get_stealth_script(profile: Dict[str, Any] | None = None) -> str:
    _ = profile
    return ""
