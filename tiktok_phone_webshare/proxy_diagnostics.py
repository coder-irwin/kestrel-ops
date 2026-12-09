"""Compatibility bridge exposing `tiktok_shared.proxy_manager` (DataImpulse only)."""
import sys
from pathlib import Path

_SHARED = str(Path(__file__).resolve().parent.parent / "tiktok_shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)

from error_classifier import classify_proxy_error  # noqa: E402,F401
from proxy_manager import (  # noqa: E402,F401
    DataImpulseProxyManager,
    ProxyDiagnosticReport,
    diagnose_dns,
    format_dataimpulse_sticky_config as build_sticky_session_proxy,
)
