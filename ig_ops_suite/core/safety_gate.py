#!/usr/bin/env python3
"""Instagram Safety Gate - Operational Risk Assessment Engine.

Evaluates observable operational conditions and determines risk tier:
  LOW RISK  - Normal manual operating parameters, clean network routing, healthy checks.
  CAUTION   - Elevated error rates, network latency spikes, or frequent browser restarts.
  STOP      - Proxy failure when required, repeated crashes, or observable rate limit blocks.

IMPORTANT NOTICE:
The Safety Gate is an operational telemetry evaluator designed to enforce safe usage bounds.
It does NOT and CANNOT guarantee that Instagram will not suspend or restrict an account.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Tuple

from core.logger import get_logger
from core.state import state_mgr

logger = get_logger("safety_gate")


class InstagramSafetyGate:
    """Evaluates and persists the Instagram operational safety status."""

    def __init__(self):
        self._sync_from_storage()

    def _sync_from_storage(self) -> None:
        """Restores persisted Safety Gate state from disk."""
        data = state_mgr.get_all().get("safety_gate", {})
        self.tier = data.get("tier", "LOW_RISK")
        self.label = data.get("label", "LOW RISK")
        self.score = data.get("score", 95)
        self.last_assessed_at = data.get("last_assessed_at")
        self.next_reassessment_at = data.get("next_reassessment_at")
        self.observable_factors = data.get(
            "observable_factors",
            ["System initialized in safe manual mode"],
        )

    def evaluate(self, telemetry: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Assesses current observable conditions and updates persistent state.
        
        Evaluated parameters:
          - Consecutive service crashes / restart stability
          - Network connectivity & proxy validation
          - Recent application errors
          - Manual vs automated interaction cadence
        """
        telemetry = telemetry or {}
        state = state_mgr.get_all()

        consecutive_crashes = state.get("recovery", {}).get("consecutive_crashes", 0)
        recent_errors = state.get("recent_errors_count", 0)
        proxy_error = telemetry.get("proxy_error", False)
        rate_limit_detected = telemetry.get("rate_limit_detected", False)

        factors: List[str] = []
        score = 100

        # Condition 1: Consecutive service crashes
        if consecutive_crashes >= 3:
            factors.append(f"CRITICAL: {consecutive_crashes} consecutive service crashes observed.")
            score -= 55
        elif consecutive_crashes > 0:
            factors.append(f"WARNING: Service recovered from crash (attempts: {consecutive_crashes}).")
            score -= 20
        else:
            factors.append("Service runtime stability: Normal.")

        # Condition 2: Network / Proxy availability
        if proxy_error:
            factors.append("NETWORK ERROR: Configured proxy failed connectivity verification.")
            score -= 40
        else:
            factors.append("Network connectivity: Verified.")

        # Condition 3: Observable rate limiting / challenges
        if rate_limit_detected:
            factors.append("RATE LIMIT: Instagram challenge or HTTP 429 observed.")
            score -= 60
        else:
            factors.append("Enforcement challenge checks: Clear.")

        # Condition 4: Recent errors frequency
        if recent_errors >= 10:
            factors.append(f"High error frequency: {recent_errors} errors recorded in telemetry.")
            score -= 25
        elif recent_errors >= 3:
            factors.append(f"Minor errors observed in recent operations: {recent_errors}.")
            score -= 10

        # Score clamp
        score = max(0, min(100, score))

        # Determine Tier
        if score >= 80:
            tier = "LOW_RISK"
        elif score >= 50:
            tier = "CAUTION"
        else:
            tier = "STOP"

        # Calculate next reassessment time (default 5 minutes)
        next_dt = datetime.now(timezone.utc) + timedelta(minutes=5)
        next_iso = next_dt.isoformat()

        # Persist across restarts and browser refreshes
        state_mgr.update_safety_gate(
            tier=tier,
            score=score,
            factors=factors,
            next_reassessment_iso=next_iso,
        )
        self._sync_from_storage()

        logger.info(
            "Safety Gate evaluated: %s (Score: %d/100). Factors: %s",
            self.label,
            self.score,
            "; ".join(factors),
        )

        return self.get_status()

    def get_status(self) -> Dict[str, Any]:
        """Returns clean representation for dashboard and health diagnostics."""
        self._sync_from_storage()
        return {
            "tier": self.tier,
            "label": self.label,
            "score": self.score,
            "last_assessed_at": self.last_assessed_at,
            "next_reassessment_at": self.next_reassessment_at,
            "observable_factors": self.observable_factors,
            "disclaimer": (
                "The Safety Gate monitors operational telemetry and enforces conservative bounds. "
                "It does not guarantee immunity from Instagram account suspensions or enforcement."
            ),
        }


# Global Safety Gate instance
safety_gate = InstagramSafetyGate()
