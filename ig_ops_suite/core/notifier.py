#!/usr/bin/env python3
"""Cross-platform Desktop & Dashboard Notification Engine for DataImpulse Proxy Quota.

Provides instant OS desktop notifications and UI alerts whenever DataImpulse residential
proxy traffic is exhausted (407 TRAFFIC_EXHAUSTED / 402 Payment Required / USER_RATE_LIMIT_EXCEEDED).

Supported Platforms:
  - macOS: Native osascript display notification with sound
  - Windows: Native PowerShell WinForms / Toast balloon notifications
  - Linux: Native notify-send desktop notifications
  - Web UI: Real-time SSE / REST alert banner with 1-click top-up link
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Dict, Optional

from core.logger import get_logger
from core.state import state_mgr

logger = get_logger("notifier")

DATAIMPULSE_TOPUP_URL = "https://app.dataimpulse.com/plans"
DATAIMPULSE_DASHBOARD_URL = "https://app.dataimpulse.com/dashboard"
DATAIMPULSE_AUTORECHARGE_URL = "https://docs.dataimpulse.com/billing/auto-recharge.md"

# Error keywords signaling proxy bandwidth exhaustion
EXHAUSTION_KEYWORDS = (
    "407 TRAFFIC_EXHAUSTED",
    "TRAFFIC_EXHAUSTED",
    "407 NO_USER",
    "407 USER_BLOCKED",
    "USER_RATE_LIMIT_EXCEEDED",
    "402 PAYMENT REQUIRED",
    "HTTP ERROR 402",
    "HTTP ERROR 407",
    "TUNNEL CONNECTION FAILED: 407",
)


def send_desktop_notification(
    title: str,
    message: str,
    subtitle: str = "Kestrel Instagram Suite",
    sound_name: str = "Basso",
) -> bool:
    """Delivers native desktop notification across macOS, Windows, and Linux."""
    logger.info("Triggering Desktop Notification: '%s' - %s", title, message)

    # Always log an unmistakable terminal alert banner
    banner = f"\n\033[1;91m{'='*60}\nALERT: {title.upper()}\n{message}\nDirect Top-Up URL: {DATAIMPULSE_TOPUP_URL}\n{'='*60}\033[0m\a\n"
    print(banner, file=sys.stderr, flush=True)

    try:
        if sys.platform == "darwin":
            # macOS native notification via AppleScript
            escaped_msg = message.replace('"', '\\"')
            escaped_title = title.replace('"', '\\"')
            escaped_sub = subtitle.replace('"', '\\"')
            script = f'display notification "{escaped_msg}" with title "{escaped_title}" subtitle "{escaped_sub}" sound name "{sound_name}"'
            proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5)
            return proc.returncode == 0

        elif sys.platform.startswith("win"):
            # Windows PowerShell notification
            ps_title = title.replace("'", "''")
            ps_msg = message.replace("'", "''")
            ps_script = (
                "[reflection.assembly]::loadwithpartialname('System.Windows.Forms') | Out-Null; "
                "[reflection.assembly]::loadwithpartialname('System.Drawing') | Out-Null; "
                "$n = New-Object System.Windows.Forms.NotifyIcon; "
                "$n.Icon = [System.Drawing.SystemIcons]::Warning; "
                "$n.Visible = $True; "
                f"$n.ShowBalloonTip(10000, '{ps_title}', '{ps_msg}', [System.Windows.Forms.ToolTipIcon]::Warning); "
                "Start-Sleep -Milliseconds 600; "
                "$n.Dispose()"
            )
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=8,
            )
            return proc.returncode == 0

        elif sys.platform.startswith("linux"):
            # Linux notify-send
            if shutil.which("notify-send"):
                proc = subprocess.run(
                    ["notify-send", "-u", "critical", "-a", subtitle, title, message],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return proc.returncode == 0

    except Exception as e:
        logger.warning("Desktop notification delivery failed (%s): %s", sys.platform, e)

    return False


class ProxyQuotaManager:
    """Monitors DataImpulse proxy bandwidth and triggers instant top-up alerts."""

    def __init__(self, cooldown_seconds: int = 300):
        self.cooldown_seconds = cooldown_seconds
        self._last_alert_time: float = 0.0
        self._lock = threading.Lock()
        self._is_exhausted: bool = False
        self._last_reason: str = ""

    def is_exhaustion_error(self, error_str: Optional[str]) -> bool:
        """Determines if an error string matches DataImpulse quota exhaustion."""
        if not error_str:
            return False
        err_upper = error_str.upper()
        if "PROXY AUTHENTICATION REQUIRED" in err_upper or "AUTH_FAILED" in err_upper:
            return False
        return any(kw in err_upper for kw in EXHAUSTION_KEYWORDS)

    def process_network_check(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """Inspects network diagnostic result and notifies immediately if proxy quota depleted."""
        status = result.get("status")
        err = result.get("error", "")

        is_exhausted = (status == "error" and self.is_exhaustion_error(err))

        with self._lock:
            now = time.time()
            if is_exhausted:
                self._is_exhausted = True
                self._last_reason = err

                # Add top-up metadata to diagnostic result
                result["topup_required"] = True
                result["topup_reason"] = err
                result["topup_url"] = DATAIMPULSE_TOPUP_URL
                result["dashboard_url"] = DATAIMPULSE_DASHBOARD_URL
                result["auto_recharge_url"] = DATAIMPULSE_AUTORECHARGE_URL

                # Check debounce cooldown
                if (now - self._last_alert_time) >= self.cooldown_seconds:
                    self._last_alert_time = now
                    msg = (
                        "DataImpulse proxy traffic is EXHAUSTED! "
                        "Immediate top-up required to resume automation. "
                        f"Go to: {DATAIMPULSE_TOPUP_URL}"
                    )
                    send_desktop_notification(
                        title="WARNING: DataImpulse Proxy Quota Alert",
                        message=msg,
                        subtitle="Kestrel Instagram Suite",
                        sound_name="Basso",
                    )
                    logger.critical(
                        "ALERT: [DATAIMPULSE QUOTA EXHAUSTED] Error: %s | Top-up URL: %s",
                        err,
                        DATAIMPULSE_TOPUP_URL,
                    )
            else:
                # If recovering from exhausted state, notify user that proxy is restored
                if self._is_exhausted and status == "online":
                    self._is_exhausted = False
                    self._last_reason = ""
                    exit_ip = result.get("exit_ip", "Active")
                    send_desktop_notification(
                        title="DataImpulse Proxy Restored",
                        message=f"Proxy traffic active! Verified via {exit_ip}.",
                        subtitle="Kestrel Instagram Suite",
                        sound_name="Glass",
                    )
                    logger.info("DataImpulse proxy bandwidth restored (Exit IP: %s)", exit_ip)

                result["topup_required"] = False
                result["topup_reason"] = None
                result["topup_url"] = DATAIMPULSE_TOPUP_URL
                result["dashboard_url"] = DATAIMPULSE_DASHBOARD_URL

        return result

    def get_status(self) -> Dict[str, Any]:
        """Returns current quota status for dashboard and APIs."""
        with self._lock:
            return {
                "topup_required": self._is_exhausted,
                "reason": self._last_reason if self._is_exhausted else None,
                "topup_url": DATAIMPULSE_TOPUP_URL,
                "dashboard_url": DATAIMPULSE_DASHBOARD_URL,
                "auto_recharge_url": DATAIMPULSE_AUTORECHARGE_URL,
                "last_alert_time": self._last_alert_time if self._last_alert_time > 0 else None,
            }

    def trigger_test_alert(self) -> bool:
        """Manually fires a test notification to verify OS alerts."""
        return send_desktop_notification(
            title="DataImpulse Alert Test",
            message="Test notification from Kestrel Instagram Suite. Quota alerts will appear like this.",
            subtitle="Proxy Quota Notification Test",
            sound_name="Glass",
        )


# Global singleton
proxy_quota_mgr = ProxyQuotaManager()
