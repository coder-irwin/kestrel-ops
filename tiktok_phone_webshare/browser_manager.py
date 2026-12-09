"""Compatibility bridge exposing `tiktok_shared.browser_manager`."""
import importlib.util
import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parent.parent / "tiktok_shared"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

_TARGET = _SHARED / "browser_manager.py"
_SPEC = importlib.util.spec_from_file_location("_tiktok_shared_browser_manager", _TARGET)
assert _SPEC and _SPEC.loader
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)

BrowserRunTelemetry = _MOD.BrowserRunTelemetry
TikTokBrowserManager = _MOD.TikTokBrowserManager
ManagedPlaywrightSession = _MOD.TikTokBrowserManager
detect_supported_browsers = _MOD.detect_supported_browsers
__all__ = ["BrowserRunTelemetry", "ManagedPlaywrightSession", "TikTokBrowserManager", "detect_supported_browsers"]
