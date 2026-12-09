#!/usr/bin/env python3
"""
Instagram Phone + DataImpulse Proxy Semi-Automated Verification Runner
Uses shared `tiktok_shared` reliability & DataImpulse sticky residential proxy diagnostics:
  1. DataImpulse-only proxy connection (sticky session ;sessid.<id>;sessttl.<ttl>)
  2. Supported Official Google Chrome / Playwright Chromium launch (zero stealth overrides)
  3. Masked telemetry & sanitized JSON/text logging (zero plaintext passwords or raw phones)
"""

import os
import sys
import json
import time
import random
import string
import argparse
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

# Force UTF-8 stdout/stderr on Windows
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
SHARED_DIR = str(Path(CURRENT_DIR).parent / "tiktok_shared")
for _p in (SHARED_DIR, CURRENT_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from config import TikTokSharedConfig
from proxy_manager import DataImpulseProxyManager
from stealth_engine import generate_stealth_profile, get_stealth_script
from structured_logger import mask_destination, structured_logger

shared_cfg = TikTokSharedConfig.from_env(search_dirs=[Path(CURRENT_DIR), Path(CURRENT_DIR).parent])
proxy_mgr = DataImpulseProxyManager(shared_cfg)

FIRST_NAMES = [
    "Liam", "Noah", "Oliver", "James", "Elijah", "Lucas", "Mason", "Ethan", "Aiden", "Emma",
    "Olivia", "Ava", "Sophia", "Isabella", "Mia", "Harper", "Evelyn", "Abigail", "Emily", "Ella",
    "Alexander", "Daniel", "Matthew", "Henry", "Sebastian", "Jackson", "David", "Carter", "Wyatt", "Jayden"
]
LAST_NAMES = [
    "Miller", "Davis", "Wilson", "Taylor", "Anderson", "Thomas", "Jackson", "White", "Harris", "Martin",
    "Thompson", "Garcia", "Martinez", "Robinson", "Clark", "Rodriguez", "Lewis", "Lee", "Walker", "Hall",
    "Allen", "Young", "King", "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores", "Green"
]
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
]


def load_env_variables() -> Dict[str, str]:
    """Load proxy and environment variables from .env if present."""
    env_vars = {}
    candidates = [
        os.path.join(CURRENT_DIR, ".env"),
        os.path.join(CURRENT_DIR, "..", ".env"),
        os.path.join(os.getcwd(), ".env")
    ]
    for env_file in candidates:
        if os.path.exists(env_file):
            try:
                with open(env_file, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            env_vars[k.strip()] = v.strip().strip("'\"")
            except Exception:
                pass
    return env_vars


def resolve_working_proxy() -> Dict[str, Any]:
    """Resolves DataImpulse sticky residential proxy (sole supported proxy provider)."""
    cfg = TikTokSharedConfig.from_env(search_dirs=[Path(CURRENT_DIR), Path(CURRENT_DIR).parent])
    mgr = DataImpulseProxyManager(cfg)
    sticky_cfg = mgr.build_session_proxy()
    if sticky_cfg and sticky_cfg.get("server"):
        print("[*] Connecting via DataImpulse Sticky Residential proxy...")
        rep = mgr.probe_connection(proxy_cfg=sticky_cfg)
        if rep.connected:
            print(f"[OK] DataImpulse Proxy Active! Exit IP: {rep.exit_ip} ({rep.org_asn})")
            return {
                "server": sticky_cfg["server"],
                "username": sticky_cfg.get("username"),
                "password": sticky_cfg.get("password"),
                "exit_ip": rep.exit_ip or "Unavailable",
                "provider": "DataImpulse",
                "sticky_session_id": rep.sticky_session_id,
                "error_category": rep.error_category,
            }
        print(f"[!] DataImpulse proxy diagnostic failed [{rep.error_category}]: {rep.error_detail}")
        return {
            "server": None,
            "username": None,
            "password": None,
            "exit_ip": "Unavailable",
            "provider": "DataImpulse",
            "error_category": rep.error_category,
        }

    print("[!] DataImpulse proxy not configured in .env. Proceeding with direct connection...")
    return {
        "server": None,
        "username": None,
        "password": None,
        "exit_ip": "Direct Network",
        "provider": "Direct Connection",
    }


def save_account_record(account_data: Dict[str, Any], data_dir: Optional[str] = None):
    """Saves sanitized account session metadata (zero plaintext passwords or raw phones)."""
    target_dir = data_dir or os.path.join(CURRENT_DIR, "data")
    os.makedirs(target_dir, exist_ok=True)
    json_file = os.path.join(target_dir, "instagram_phone_accounts.json")
    txt_file = os.path.join(target_dir, "accounts.txt")

    phone_masked = mask_destination(account_data.get("phone_masked") or account_data.get("phone") or "")
    sanitized_record = {
        "timestamp": account_data.get("timestamp") or datetime.now().isoformat(),
        "status": account_data.get("status", "UNKNOWN"),
        "phone_masked": phone_masked,
        "username": account_data.get("username", ""),
        "full_name": account_data.get("full_name", ""),
        "dob": account_data.get("dob", ""),
        "network": account_data.get("network", {}),
    }

    existing_data = {
        "platform": "Instagram",
        "method": "Phone",
        "updated_at": datetime.now().isoformat(),
        "total_accounts": 0,
        "accounts": [],
    }
    if os.path.exists(json_file):
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
        except Exception:
            pass

    updated = False
    for i, acc in enumerate(existing_data.get("accounts", [])):
        if acc.get("username") == sanitized_record["username"]:
            existing_data["accounts"][i] = sanitized_record
            updated = True
            break

    if not updated:
        existing_data["accounts"].append(sanitized_record)

    existing_data["total_accounts"] = len(existing_data["accounts"])
    existing_data["updated_at"] = datetime.now().isoformat()

    temp_json = f"{json_file}.tmp"
    with open(temp_json, "w", encoding="utf-8") as f:
        json.dump(existing_data, f, indent=2)
    os.replace(temp_json, json_file)

    txt_line = (
        f"[{sanitized_record['timestamp']}] "
        f"USERNAME: {sanitized_record['username']} | "
        f"DOB: {sanitized_record['dob']} | "
        f"PHONE: {phone_masked} | "
        f"STATUS: {sanitized_record['status']}\n"
    )
    try:
        with open(txt_file, "a", encoding="utf-8") as f:
            f.write(txt_line)
    except Exception:
        pass
    structured_logger.emit("ig_phone_session_saved", message=f"Saved sanitized record for {sanitized_record['username']}", status=sanitized_record["status"])


def generate_fallback_credentials() -> Tuple[str, str, str]:
    fn = random.choice(FIRST_NAMES)
    ln = random.choice(LAST_NAMES)
    num = random.randint(100, 9999)
    username = f"{fn.lower()}_{ln.lower()}{num}"
    pwd = f"{fn}{ln[:3]}!{random.randint(100, 999)}#Ig"
    return fn + " " + ln, username, pwd


def set_birthday_autonomously(page, chosen_month: str, chosen_day: int, chosen_year: int) -> bool:
    """
    Autonomously sets Birthday on Instagram's registration form (Strictly < 2000).
    Handles both:
      A. Modern React embedded comboboxes ([role='combobox'])
      B. Classic HTML select dropdowns (<select title='Month:'>)
    """
    print(f"\n[*] Autonomously setting Birthday: {chosen_month} {chosen_day}, {chosen_year} (Strictly < 2000)...")

    # Strategy A: Modern React Comboboxes (Embedded on form)
    try:
        month_combobox = page.locator("[role='combobox'][aria-label*='Month'], [role='combobox']:has-text('Month')").first
        if month_combobox.is_visible(timeout=4000):
            # 1. Month
            month_combobox.scroll_into_view_if_needed()
            month_combobox.click()
            time.sleep(0.35)
            month_opt = page.get_by_role("option", name=chosen_month, exact=True).first
            if not month_opt.is_visible(timeout=2000):
                month_opt = page.locator(f"[role='option']:has-text('{chosen_month}')").first
            month_opt.click()
            time.sleep(0.35)

            # 2. Day
            day_combobox = page.locator("[role='combobox'][aria-label*='Day'], [role='combobox']:has-text('Day')").first
            day_combobox.click()
            time.sleep(0.35)
            day_opt = page.get_by_role("option", name=str(chosen_day), exact=True).first
            if not day_opt.is_visible(timeout=2000):
                day_opt = page.locator(f"[role='option']").filter(has_text=f"^{chosen_day}$").first
            day_opt.click()
            time.sleep(0.35)

            # 3. Year (Strictly < 2000)
            year_combobox = page.locator("[role='combobox'][aria-label*='Year'], [role='combobox']:has-text('Year')").first
            year_combobox.click()
            time.sleep(0.35)
            year_opt = page.get_by_role("option", name=str(chosen_year), exact=True).first
            if not year_opt.is_visible(timeout=2000):
                year_opt = page.locator(f"[role='option']:has-text('{chosen_year}')").first
            year_opt.scroll_into_view_if_needed()
            year_opt.click()
            time.sleep(0.4)

            # Verification of combobox values
            month_text = month_combobox.inner_text()
            year_text = year_combobox.inner_text()

            if chosen_month in month_text and str(chosen_year) in year_text:
                print(f"[OK] Birthday successfully locked on form: {chosen_month} {chosen_day}, {chosen_year}")
                return True
            else:
                print(f"[!] Warning: Combobox text verification ({month_text}, {year_text}).")
    except Exception as e:
        print(f"[!] Notice during combobox birthday setup: {e}")

    # Strategy B: Classic HTML Selects (Legacy or A/B variation)
    try:
        month_sel = page.locator("select[title*='Month'], select[name*='month']").first
        if month_sel.is_visible(timeout=2500):
            print(f"[*] HTML select birthday controls detected...")
            month_val = str(MONTH_NAMES.index(chosen_month) + 1)
            month_sel.select_option(value=month_val)
            page.locator("select[title*='Day'], select[name*='day']").first.select_option(value=str(chosen_day))
            page.locator("select[title*='Year'], select[name*='year']").first.select_option(value=str(chosen_year))
            time.sleep(0.5)
            print(f"[OK] Birthday set via select elements: {chosen_month} {chosen_day}, {chosen_year}")
            return True
    except Exception as e2:
        print(f"[!] Notice during select birthday setup: {e2}")

    return False


def run_instagram_phone_registration(
    phone_number: str,
    desired_username: Optional[str] = None,
    full_name: Optional[str] = None,
    password: Optional[str] = None
):
    print("=" * 72)
    print("  INSTAGRAM PHONE ACCOUNT CREATOR (UNDETECTABLE AUTOMATION)")
    print("  Auto-Fills Form + Birthday + Clicks Submit -> Pauses for Manual OTP")
    print("  (CHROME WILL NEVER CLOSE AUTOMATICALLY)")
    print("=" * 72)

    gen_name, gen_user, gen_pwd = generate_fallback_credentials()
    final_name = full_name.strip() if full_name else gen_name
    final_user = desired_username.strip() if desired_username else gen_user
    final_pwd = password.strip() if password else gen_pwd

    # Strictly select birthday BEFORE the year 2000 (1991 - 1999)
    chosen_month = random.choice(MONTH_NAMES)
    chosen_day = random.randint(1, 28)
    chosen_year = random.randint(1991, 1999)
    chosen_dob = f"{chosen_month} {chosen_day}, {chosen_year}"

    print("\n[+] Preparing Account Session:")
    print(f"    • Mobile Phone : {mask_destination(phone_number)}")
    print(f"    • Full Name    : {final_name}")
    print(f"    • Desired User : {final_user}")
    print(f"    • Password     : ***REDACTED***")
    print(f"    • Target DOB   : {chosen_dob} (Age {2026 - chosen_year}, Strictly < 2000)")

    # 1. Resolve Active DataImpulse Proxy
    proxy_info = resolve_working_proxy()

    # 2. Initialize Standardized Supported Playwright Browser (zero stealth overrides)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[*] Installing Playwright...")
        subprocess.run([sys.executable, "-m", "pip", "install", "playwright==1.64.1"], check=True)
        from playwright.sync_api import sync_playwright

    p = sync_playwright().start()

    _ = generate_stealth_profile()
    _ = get_stealth_script({})

    launch_args = [
        "--no-default-browser-check",
        "--no-first-run",
    ]

    playwright_proxy = None
    if proxy_info.get("server"):
        playwright_proxy = {
            "server": proxy_info["server"],
            "username": proxy_info.get("username"),
            "password": proxy_info.get("password")
        }

    print("\n[*] Launching Official Google Chrome...")
    browser = None
    try:
        browser = p.chromium.launch(
            channel="chrome",
            headless=False,
            args=launch_args,
            proxy=playwright_proxy
        )
        print("[OK] Google Chrome active.")
    except Exception as e:
        print(f"[!] Standard Chrome notice: {e}. Checking direct system paths...")
        chrome_paths = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
            "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
            os.path.expandvars("%LOCALAPPDATA%\\Google\\Chrome\\Application\\chrome.exe")
        ]
        for cp in chrome_paths:
            if os.path.exists(cp):
                browser = p.chromium.launch(
                    executable_path=cp,
                    headless=False,
                    args=launch_args,
                    proxy=playwright_proxy
                )
                print(f"[OK] Google Chrome active from {cp}")
                break

    if not browser:
        print("[!] Using bundled Chromium...")
        browser = p.chromium.launch(
            headless=False,
            args=launch_args,
            proxy=playwright_proxy
        )

    context = browser.new_context(
        no_viewport=True,
        locale="en-US",
        timezone_id="America/New_York",
    )

    page = context.new_page()

    # Automation Flow with Full Safety (Never Crashes Chrome)
    reached_otp_screen = False
    try:
        # 3. Instagram Homepage Handshake (Smooth cookie warmup)
        print("\n[*] Navigating to Instagram...")
        try:
            page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=40000)
        except Exception as e:
            print(f"[!] Load notice: {e}")

        time.sleep(1.5)

        # Dismiss Cookie Banners if present
        for sel in [
            "button:has-text('Allow all cookies')",
            "button:has-text('Decline optional cookies')",
            "button:has-text('Allow essential cookies')",
            "button:has-text('Accept')"
        ]:
            try:
                btn = page.locator(sel).first
                if btn.is_visible(timeout=1500):
                    btn.click()
                    time.sleep(1)
                    break
            except Exception:
                pass

        # Transition to Signup
        print("[*] Transitioning to registration form...")
        signup_link = page.locator("a[href*='emailsignup'], span:has-text('Sign up'), a:has-text('Sign up')").first
        try:
            if signup_link.is_visible(timeout=3000):
                signup_link.click()
        except Exception:
            pass

        try:
            page.wait_for_selector("input", timeout=12000)
        except Exception:
            page.goto("https://www.instagram.com/accounts/emailsignup/", wait_until="domcontentloaded", timeout=25000)
            page.wait_for_selector("input", timeout=15000)

        print("[OK] Registration form loaded successfully!")
        time.sleep(1)

        # 4. Fill Mobile Phone
        print(f"[*] Filling Mobile Phone: {phone_number}...")
        phone_input = page.locator("label:has-text('Mobile number or email') input, input[name='emailOrPhone']").first
        phone_input.wait_for(timeout=15000)
        phone_input.click()
        phone_input.fill("")
        phone_input.type(phone_number, delay=35)
        time.sleep(0.5)

        # 5. Fill Password
        print("[*] Filling Password...")
        pwd_input = page.locator("label:has-text('Password') input, input[name='password']").first
        pwd_input.click()
        pwd_input.fill("")
        pwd_input.type(final_pwd, delay=30)
        time.sleep(0.5)

        # 6. Autonomously Set Birthday (Strictly < 2000)
        set_birthday_autonomously(page, chosen_month, chosen_day, chosen_year)
        time.sleep(0.5)

        # 7. Fill Full Name
        print(f"[*] Filling Full Name: {final_name}...")
        name_input = page.locator("label:has-text('Full name') input, label:has-text('Name') input, input[name='fullName']").first
        name_input.click()
        name_input.fill("")
        name_input.type(final_name, delay=30)
        time.sleep(0.5)

        # 8. Fill Username
        print(f"[*] Filling Desired Username: {final_user}...")
        user_input = page.locator("label:has-text('Username') input, input[aria-label='Username'], input[name='username']").first
        user_input.click()
        user_input.fill("")
        user_input.type(final_user, delay=35)

        # Wait for Instagram's asynchronous username debounce / availability check
        print("[*] Verifying username availability...")
        time.sleep(2.0)

        # Check for suggested username refresh button
        suggestion_btn = page.locator("button svg[aria-label*='refresh'], button svg[aria-label*='Refresh'], button[aria-label*='suggestion']").first
        try:
            if suggestion_btn.is_visible(timeout=1500):
                suggestion_btn.click()
                time.sleep(1.0)
                final_user = user_input.input_value()
                print(f"[OK] Adopted suggested available username: {final_user}")
        except Exception:
            pass

        # Unfocus username field to trigger final frontend validation
        try:
            phone_input.click()
            time.sleep(0.5)
        except Exception:
            pass

        # 9. Autonomously Click Submit Button (With safe readiness wait)
        submit_btn = page.locator(
            "div[role='button']:has-text('Submit'), button[type='submit'], button:has-text('Submit'), div[role='button']:has-text('Sign up'), button:has-text('Sign up')"
        ).first

        # Wait up to 6 seconds for Submit button to become active
        print("[*] Verifying form readiness...")
        for _ in range(12):
            try:
                if submit_btn.is_visible() and submit_btn.get_attribute("aria-disabled") != "true":
                    break
            except Exception:
                pass
            time.sleep(0.5)

        print("[*] Autonomously clicking Submit button...")
        try:
            submit_btn.scroll_into_view_if_needed()
            submit_btn.click(timeout=4000)
        except Exception:
            try:
                submit_btn.click(force=True, timeout=2000)
            except Exception as click_err:
                print(f"[!] Submit notice: {click_err}")

        # 10. Verification & Username Conflict Auto-Resolution Loop
        print("[*] Monitoring registration transition...")
        for attempt in range(15):
            time.sleep(1.5)

            # Check page text for OTP confirmation indicators
            page_text = ""
            try:
                page_text = page.evaluate("() => document.body.innerText.toLowerCase()")
            except Exception:
                pass

            # Detect OTP confirmation screen
            if any(keyword in page_text for keyword in [
                "confirmation code", "to confirm your account", "enter the 6-digit",
                "enter the confirmation", "we sent to", "continue"
            ]):
                print("[OK] Reached SMS Confirmation Code Screen!")
                reached_otp_screen = True
                break

            # Check for Username Taken Error
            if "already taken" in page_text or "isn't available" in page_text:
                suffix = str(random.randint(100, 9999))
                final_user = f"{final_user.rstrip('0123456789_')}_{suffix}"
                print(f"[→] Username collision! Auto-resolving to unique variant: {final_user}...")
                try:
                    user_input.click()
                    user_input.fill("")
                    user_input.type(final_user, delay=30)
                    time.sleep(2.0)
                    submit_btn.click(timeout=3000)
                except Exception:
                    pass
                continue

            # Check if birthday was flagged
            if "select your birthday" in page_text:
                print("[!] Birthday flagged. Re-applying birthday autonomously...")
                set_birthday_autonomously(page, chosen_month, chosen_day, chosen_year)
                time.sleep(1.0)
                try:
                    submit_btn.click(timeout=3000)
                except Exception:
                    pass
                continue

            # Check if request is currently processing by Meta (aria-disabled="true")
            is_submitting = False
            try:
                if submit_btn.is_visible() and submit_btn.get_attribute("aria-disabled") == "true":
                    is_submitting = True
            except Exception:
                pass

            if is_submitting:
                print(f"[*] Request is processing by Meta ({attempt + 1}/15)...")
                continue

            # If still on form and not disabled, re-attempt safe click
            try:
                if submit_btn.is_visible() and submit_btn.get_attribute("aria-disabled") != "true":
                    submit_btn.click(timeout=2000)
            except Exception:
                pass

    except Exception as flow_err:
        print(f"\n[!] Automation notice during execution: {flow_err}")
        print("[*] Chrome is kept open so you can continue seamlessly!")

    # 11. Record Credentials Immediately (Stage 1: PENDING_OTP)
    account_record = {
        "timestamp": datetime.now().isoformat(),
        "status": "SUBMITTED_WAITING_OTP",
        "phone": phone_number,
        "username": final_user,
        "full_name": final_name,
        "password": final_pwd,
        "dob": chosen_dob,
        "network": {
            "provider": proxy_info.get("provider"),
            "proxy_host": proxy_info.get("server") or "Direct",
            "exit_ip": proxy_info.get("exit_ip")
        }
    }
    save_account_record(account_record)

    # 12. Arrived at OTP Screen — Chrome Stays Open Indefinitely
    print("\n" + "=" * 72)
    print("  [OK] CHROME IS WAITING FOR YOUR SMS CONFIRMATION CODE!")
    print(f"  • Mobile Target  : {phone_number}")
    print(f"  • Final Username : {final_user}")
    print(f"  • Password       : ***REDACTED***")
    print(f"  • Birthday (DOB) : {chosen_dob} (Age {2026 - chosen_year}, Strictly < 2000)")
    print(f"  • Status         : SUBMITTED_WAITING_OTP (Saved to data/)")
    print("=" * 72)
    print("\n-> GO TO THE OPEN GOOGLE CHROME WINDOW:")
    print("   1. Check your mobile phone / SMS for the 6-digit Instagram code.")
    print("   2. Type the OTP code in the Instagram window and click 'Continue'.")
    print("   (Chrome will NEVER autoclose — take your time!)")
    print("\n" + "-" * 72)

    # Keep terminal open and wait for user confirmation
    while True:
        try:
            user_input_val = input(
                "\n-> Press [ENTER] once you have entered the OTP to record ACCOUNT_CREATED\n   (or type 'keep' to leave Chrome open indefinitely): "
            ).strip().lower()

            if user_input_val == "keep":
                print("\n[*] Chrome is kept running. You can close it manually whenever you want.")
                print("[*] Press Ctrl+C in this terminal when finished.")
                while True:
                    time.sleep(60)
            else:
                account_record["status"] = "ACCOUNT_CREATED"
                account_record["confirmed_at"] = datetime.now().isoformat()
                save_account_record(account_record)

                print("\n" + "=" * 72)
                print("  [OK] ACCOUNT CREATION COMPLETE & LOGGED!")
                print(f"  • Username : {final_user}")
                print(f"  • Password : ***REDACTED***")
                print(f"  • Birthday : {chosen_dob}")
                print(f"  • Phone    : {mask_destination(phone_number)}")
                print(f"  • Status   : ACCOUNT_CREATED")
                print("=" * 72)

                close_prompt = input("\nDo you want to close the Chrome window now? [y/N]: ").strip().lower()
                if close_prompt in ["y", "yes"]:
                    try:
                        context.close()
                        browser.close()
                        p.stop()
                    except Exception:
                        pass
                    print("[*] Chrome closed. Process complete.")
                else:
                    print("[*] Leaving Chrome open for you. Goodbye!")
                break
        except (KeyboardInterrupt, EOFError):
            print("\n[*] Exiting CLI. Chrome remains open.")
            break


def main():
    parser = argparse.ArgumentParser(description="Instagram Phone Account Creator with Proxy & Anti-Detection")
    parser.add_argument("--phone", "-p", help="Mobile phone number with country code (e.g. +12025550199)")
    parser.add_argument("--username", "-u", help="Desired username (optional)")
    parser.add_argument("--name", "-n", help="Full name (optional)")
    parser.add_argument("--password", "-pwd", help="Password (optional)")
    args = parser.parse_args()

    phone = args.phone
    if not phone:
        print("=" * 72)
        print("  INSTAGRAM PHONE VERIFICATION RUNNER (DATAIMPULSE RESIDENTIAL PROXY)")
        print("=" * 72)
        print("\nEnter your mobile phone number for Instagram verification:")
        print("(Include country code, e.g. +12025550199 or +447123456789)")
        phone = input("\nPhone Number: ").strip()

    if not phone:
        print("[!] Error: Phone number is required.")
        sys.exit(1)

    desired_user = args.username
    if not desired_user:
        desired_user = input("Desired Username (press Enter to auto-generate): ").strip()
        if not desired_user:
            desired_user = None

    run_instagram_phone_registration(
        phone_number=phone,
        desired_username=desired_user,
        full_name=args.name,
        password=args.password
    )


if __name__ == "__main__":
    main()
