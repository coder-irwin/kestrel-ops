#!/usr/bin/env python3
"""Interactive safe uninstaller for Standalone Instagram Suite.

Clearly distinguishes:
  1. SYSTEM SERVICE (launchd / systemd / Windows Task)
  2. RUNTIME CACHE & VIRTUAL ENVIRONMENT (.venv/, runtime/)
  3. APPLICATION FILES (source code & binaries)
  4. CONFIGURATION (.env)
  5. USER DATA (data/instagram_state.json, browser profile)
  6. LOGS (logs/application.log, error.log, safety.log)

Never silently deletes user data without explicit interactive confirmation.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys

from core.config import APP_DIR, CONFIG_DIR, DATA_DIR, LOGS_DIR, RUNTIME_DIR
from service_manager import service_mgr


def confirm(prompt: str, default: bool = False) -> bool:
    indicator = " [Y/n]: " if default else " [y/N]: "
    try:
        ans = input(prompt + indicator).strip().lower()
        if not ans:
            return default
        return ans in ("y", "yes")
    except (KeyboardInterrupt, EOFError):
        print("\nAborted.")
        sys.exit(0)


def main() -> int:
    print("=" * 70)
    print("  KESTREL INSTAGRAM SUITE - SAFE UNINSTALLER")
    print("=" * 70)
    print(f"Target Directory: {APP_DIR}")
    print()

    # Step 1: Stop and remove system service
    print("[1/5] Removing background system services...")
    service_mgr.uninstall_system_service()
    print("    [OK] Stopped running instances and uninstalled system persistence service.")

    # Step 2: Remove runtime & venv
    venv_dir = APP_DIR / ".venv"
    if venv_dir.is_dir() or RUNTIME_DIR.is_dir():
        if confirm("Delete isolated Python virtual environment (.venv/) and runtime cache?", default=True):
            if venv_dir.is_dir():
                shutil.rmtree(venv_dir, ignore_errors=True)
                print("    [OK] Deleted .venv/")
            if RUNTIME_DIR.is_dir():
                shutil.rmtree(RUNTIME_DIR, ignore_errors=True)
                print("    [OK] Deleted runtime/")

    # Step 3: Remove configuration
    env_file = APP_DIR / ".env"
    if env_file.is_file():
        if confirm("Delete local configuration file (.env)?", default=False):
            try:
                env_file.unlink()
                print("    [OK] Deleted .env configuration file.")
            except Exception as e:
                print(f"    [!] Notice deleting .env: {e}")
        else:
            print("    [-] Preserved .env configuration file.")

    # Step 4: User Data (Explicitly protected)
    if DATA_DIR.is_dir():
        print("\n" + "!" * 70)
        print("  WARNING: data/ contains your persistent Safety Gate state & browser profile!")
        print("!" * 70)
        if confirm("Are you SURE you want to delete all USER DATA (data/)?", default=False):
            shutil.rmtree(DATA_DIR, ignore_errors=True)
            print("    [OK] Deleted data/ directory.")
        else:
            print("    [-] Preserved data/ directory.")

    # Step 5: Logs
    if LOGS_DIR.is_dir():
        if confirm("Delete historical log files (logs/)?", default=False):
            shutil.rmtree(LOGS_DIR, ignore_errors=True)
            print("    [OK] Deleted logs/ directory.")
        else:
            print("    [-] Preserved logs/ directory.")

    # Remove generated wrappers
    for w in [APP_DIR / "instagram", APP_DIR / "start-instagram", APP_DIR / "instagram.bat", APP_DIR / "start-instagram.bat"]:
        if w.is_file():
            try:
                w.unlink()
            except Exception:
                pass

    print("\n" + "=" * 70)
    print("  UNINSTALLATION PROCEDURE FINISHED")
    print("=" * 70 + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
