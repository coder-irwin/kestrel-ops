"""Shared TikTok Automation Reliability & Diagnostics Core (`tiktok_shared`)."""

from .config import TikTokSharedConfig, shared_config
from .telemetry import TikTokTelemetry, telemetry
from .structured_logger import StructuredTelemetryLogger, mask_destination, sanitize_text, structured_logger

__all__ = [
    "TikTokSharedConfig",
    "shared_config",
    "TikTokTelemetry",
    "telemetry",
    "StructuredTelemetryLogger",
    "mask_destination",
    "sanitize_text",
    "structured_logger",
]
