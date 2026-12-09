"""Structured JSON Storage Manager for `poc_script_tiktok` (Sanitized Phase 2 Schema)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional
import uuid

_SHARED_DIR = Path(__file__).resolve().parent.parent / "tiktok_shared"
if str(_SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(_SHARED_DIR))

from structured_logger import mask_destination  # noqa: E402

SCHEMA_DEFINITION = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "TikTokVerificationSessionRecord",
    "type": "object",
    "required": ["schema_version", "created_at", "platform", "total_accounts", "accounts"],
    "properties": {
        "schema_version": {"type": "string"},
        "platform": {"type": "string"},
        "created_at": {"type": "string", "format": "date-time"},
        "total_accounts": {"type": "integer"},
        "accounts": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["account_index", "account_id", "timestamp", "status", "network", "browser", "credentials"],
                "properties": {
                    "account_index": {"type": "integer"},
                    "account_id": {"type": "string"},
                    "timestamp": {"type": "string"},
                    "status": {"type": "string"},
                    "network": {"type": "object"},
                    "browser": {"type": "object"},
                    "credentials": {"type": "object"},
                },
            },
        },
    },
}


class TikTokJSONStorageManager:
    def __init__(self, filepath: Optional[str] = None):
        if filepath is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            filepath = os.path.join(base_dir, "data", "tiktok_accounts_record.json")
        self.filepath = filepath
        os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
        self._ensure_file()

    def _ensure_file(self) -> None:
        if not os.path.exists(self.filepath) or os.path.getsize(self.filepath) == 0:
            initial_data = {
                "schema_version": "3.0.0",
                "platform": "TikTok",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "total_accounts": 0,
                "accounts": [],
            }
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(initial_data, f, indent=2)

    def load_all(self) -> Dict[str, Any]:
        self._ensure_file()
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {
                "schema_version": "3.0.0",
                "platform": "TikTok",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "total_accounts": 0,
                "accounts": [],
            }

    def save_account_record(
        self,
        account_index: int,
        status: str,
        network_data: Dict[str, Any],
        browser_data: Dict[str, Any],
        credentials: Dict[str, Any],
        notes: str = "",
    ) -> Dict[str, Any]:
        data = self.load_all()
        now_iso = datetime.now(timezone.utc).isoformat()

        record = {
            "account_index": account_index,
            "account_id": f"TT-{account_index:03d}-{str(uuid.uuid4())[:8]}",
            "timestamp": now_iso,
            "status": status,
            "network": {
                "provider": network_data.get("provider", "DataImpulse"),
                "session_id": network_data.get("session_id", ""),
                "exit_ip": network_data.get("exit_ip", ""),
                "city": network_data.get("city", ""),
                "region": network_data.get("region", ""),
                "country": network_data.get("country", "US"),
                "org_asn": network_data.get("org_asn", network_data.get("isp", "")),
                "asn_classification": network_data.get("asn_classification", ""),
            },
            "browser": {
                "engine": browser_data.get("engine", "chrome"),
                "version": browser_data.get("version", ""),
                "actual_timezone": browser_data.get("actual_timezone", browser_data.get("timezone", "")),
                "locale": browser_data.get("locale", "en-US"),
            },
            "credentials": {
                "username": str(credentials.get("username", "")).strip(),
                "email_masked": mask_destination(credentials.get("email", "")),
                "phone_masked": mask_destination(credentials.get("phone", "")),
                "dob": str(credentials.get("dob", "")).strip(),
                "notes": notes or str(credentials.get("notes", "")).strip(),
            },
        }

        existing_idx = next((i for i, a in enumerate(data["accounts"]) if a["account_index"] == account_index), None)
        if existing_idx is not None:
            data["accounts"][existing_idx] = record
        else:
            data["accounts"].append(record)
        data["total_accounts"] = len(data["accounts"])

        tmp_path = f"{self.filepath}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp_path, self.filepath)
        return record


json_manager = TikTokJSONStorageManager()
