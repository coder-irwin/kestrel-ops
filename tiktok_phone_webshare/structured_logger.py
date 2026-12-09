"""Compatibility bridge exposing `tiktok_shared.structured_logger`."""
import sys
from pathlib import Path

_SHARED = str(Path(__file__).resolve().parent.parent / "tiktok_shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)

from structured_logger import StructuredTelemetryLogger, mask_destination, sanitize_metadata, sanitize_text, structured_logger  # noqa: E402,F401
