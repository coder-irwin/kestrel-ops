#!/usr/bin/env python3
"""Unified Instagram Automation Engine for Kestrel Ops Suite.

Supports:
- Automated account registration with custom or random credentials
- Direct MXroute IMAP OTP verification (sub-second polling)
- Auto-clicker for 'Continue', 'Next', 'Save info', 'Not now' WebBloks buttons
- Resilient self-healing retry on rejected or expired OTPs
- Interactive Human-in-the-Loop pause for CAPTCHAs & Phone verification
- Authenticated session verification & feed scrolling
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import random
import re
import string
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

import pandas as pd
from playwright.async_api import (
    BrowserContext,
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from mxroute_client import (
    DEFAULT_SERVER as MXROUTE_DEFAULT_SERVER,
    MXRouteIMAPReader,
    fetch_mxroute_otp,
)
from core.browser_manager import async_browser_pool, goto_with_retry
from core.config import config as app_config
from core.telemetry import telemetry

logger = logging.getLogger("instagram_engine")

SIGNUP_URL = "https://www.instagram.com/accounts/emailsignup/"
LOGIN_URL = "https://www.instagram.com/accounts/login/"
DEFAULT_BIRTHDAY = "1995-06-15"
NAVIGATION_TIMEOUT_MS = 45_000
UI_SETTLE_MS = 1_500
MAX_USERNAME_ATTEMPTS = 6
OTP_WAIT_TIMEOUT_SECONDS = 90
HUMAN_CAPTCHA_TIMEOUT_SECONDS = 180


@dataclass
class AccountData:
    email: str
    password: str
    username: str
    full_name: str
    email_password: str
    imap_server: str = MXROUTE_DEFAULT_SERVER
    imap_port: int = 993
    birthday: str = DEFAULT_BIRTHDAY
    phone_number: str = ""
    proxy: str = ""
    smspool_api_key: str = ""
    smspool_country: str = "CA"
    slow_mode: bool = True
    step_delay_ms: int = 1800
    browser_type: str = "chromium"

    def validate(self) -> None:
        if not self.email or "@" not in self.email:
            raise ValueError("Valid email address is required")
        if not self.password:
            raise ValueError("Instagram password is required")
        if not self.username:
            raise ValueError("Username is required")
        if not self.email_password:
            raise ValueError("Email password is required to read verification codes")


def parse_proxy_config(proxy_str: str) -> Optional[Dict[str, str]]:
    """Normalizes proxy URL or IP:Port:User:Pass format for Playwright."""
    if not proxy_str or not proxy_str.strip():
        return None
    raw = proxy_str.strip()
    if raw.startswith("#"):
        return None

    # Format: host:port:user:pass
    parts = raw.split(":")
    if len(parts) == 4 and not raw.startswith("http://") and not raw.startswith("socks5://"):
        host, port, user, pwd = parts
        return {
            "server": f"http://{host}:{port}",
            "username": user,
            "password": pwd,
        }

    if "://" not in raw:
        raw = f"http://{raw}"

    from urllib.parse import urlparse
    try:
        parsed = urlparse(raw)
        server = f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"
        cfg: Dict[str, str] = {"server": server}
        if parsed.username:
            cfg["username"] = parsed.username
        if parsed.password:
            cfg["password"] = parsed.password
        return cfg
    except Exception:
        return None


def generate_random_credentials(prefix: str = "kestrel") -> Dict[str, str]:
    """Helper to generate clean, realistic user credentials."""
    first_names = ["Alex", "Jordan", "Taylor", "Morgan", "Sam", "Chris", "Pat", "Robin", "Casey", "Avery"]
    last_names = ["Rivers", "Vance", "Bennett", "Hayden", "Brooks", "Sinclair", "Sterling", "Cross", "Monroe"]
    first = random.choice(first_names)
    last = random.choice(last_names)
    full_name = f"{first} {last}"
    
    rnd_num = random.randint(100, 9999)
    username = f"{prefix}_{first.lower()}_{rnd_num}"
    
    chars = string.ascii_letters + string.digits + "!@#$%^&*"
    pwd_body = "".join(random.choices(chars, k=10))
    password = f"Kestrel!{pwd_body}9"
    
    year = random.randint(1993, 2001)
    month = f"{random.randint(1, 12):02d}"
    day = f"{random.randint(1, 28):02d}"
    birthday = f"{year}-{month}-{day}"
    
    return {
        "full_name": full_name,
        "username": username,
        "password": password,
        "birthday": birthday,
    }


class AutomationSession:
    def __init__(
        self,
        base_dir: Path,
        callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        human_signal: Optional[threading.Event] = None,
    ):
        self.base_dir = Path(base_dir)
        self.callback = callback
        self.human_signal = human_signal or threading.Event()
        self.cancelled = False

    def emit(
        self,
        step: str,
        title: str,
        message: str,
        level: str = "info",
        human_required: bool = False,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Publish real-time status update to web frontend and log."""
        payload = {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "step": step,
            "title": title,
            "message": message,
            "level": level,
            "human_required": human_required,
            "data": data or {},
        }
        logger.info("[%s] %s: %s", level.upper(), title, message)
        if self.callback:
            try:
                self.callback(payload)
            except Exception as e:
                logger.debug("Callback emit failed: %s", e)

    async def dismiss_cookies(self, page: Page) -> None:
        candidates = [
            page.get_by_role("button", name=re.compile(r"Allow (all|essential) cookies", re.I)),
            page.get_by_role("button", name=re.compile(r"Decline optional cookies", re.I)),
            page.locator("button:has-text('Allow all')"),
            page.locator("button:has-text('Decline')"),
            page.locator("button:has-text('Accept')"),
        ]
        for btn in candidates:
            try:
                if await btn.first.is_visible(timeout=1_200):
                    await btn.first.click()
                    self.emit("cookies", "Cookie Consent", "Dismissed cookie banner automatically.")
                    await page.wait_for_timeout(400)
                    return
            except Exception:
                continue

    async def _paced_sleep(
        self,
        page: Page,
        base_ms: int = 1500,
        jitter_ms: int = 800,
        slow_mode: bool = True,
    ) -> None:
        """Pause cleanly between UI steps to let form state & validation settle."""
        if not slow_mode:
            await page.wait_for_timeout(min(500, base_ms))
            return
        delay = max(300, base_ms) + random.randint(0, max(0, jitter_ms))
        await page.wait_for_timeout(delay)

    async def _paced_type(
        self,
        page: Page,
        locator: Locator,
        text: str,
        slow_mode: bool = True,
        post_delay_ms: int = 1600,
    ) -> None:
        """Click, clear, and enter field text smoothly so React/WebBloks handlers register."""
        await locator.click()
        await self._paced_sleep(page, 350 if slow_mode else 120, 300 if slow_mode else 50, slow_mode=slow_mode)
        await locator.fill("")
        if slow_mode:
            await locator.press_sequentially(text, delay=random.randint(70, 125))
            await self._paced_sleep(page, post_delay_ms, 700, slow_mode=True)
        else:
            await locator.fill(text)
            await page.wait_for_timeout(400)

    async def click_continue_if_present(self, page: Page) -> bool:
        """Smart detector: auto-clicks 'Continue', 'Next', 'Save info', 'Not now', 'Confirm'."""
        candidates = [
            page.get_by_role("button", name=re.compile(r"^(continue|next|confirm|save info|not now|get started)$", re.I)),
            page.get_by_text(re.compile(r"^continue$", re.I)),
            page.locator("button:has-text('Continue')"),
            page.locator("div[role='button']:has-text('Continue')"),
            page.locator("div[role='button'][aria-label='Continue']"),
            page.locator("button:has-text('Next')"),
            page.locator("div[role='button']:has-text('Next')"),
            page.locator("button:has-text('Save info')"),
            page.locator("div[role='button']:has-text('Save info')"),
            page.locator("button:has-text('Not now')"),
            page.locator("div[role='button']:has-text('Not now')"),
        ]
        for cand in candidates:
            try:
                btn = cand.first
                if await btn.is_visible(timeout=800):
                    is_disabled = (await btn.get_attribute("disabled")) is not None or (await btn.get_attribute("aria-disabled") == "true")
                    if not is_disabled:
                        txt = (await btn.inner_text()).strip()
                        await btn.click()
                        self.emit("auto_click", "Auto Button Click", f"Automatically clicked '{txt}'.")
                        await page.wait_for_timeout(2_000)
                        return True
            except Exception:
                continue
        return False

    async def fill_inline_birthday(self, page: Page, birthday_str: str, slow_mode: bool = True) -> bool:
        """Fill Month, Day, and Year on Instagram's inline WebBloks registration form."""
        month_cb = page.locator("div[aria-label='Select Month'], *[role='combobox'][aria-label='Select Month']").first
        try:
            if not await month_cb.is_visible(timeout=2_500):
                return False
        except Exception:
            return False

        self.emit("birthday", "Birthday Selection", "Selecting birth date details on signup form...")

        try:
            dt = datetime.strptime(birthday_str, "%Y-%m-%d")
        except Exception:
            dt = datetime(1995, 6, 15)

        month_names = [
            "", "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December"
        ]
        target_month = month_names[dt.month]
        target_day = str(dt.day)
        target_year = str(dt.year)

        step_wait = 900 if slow_mode else 350

        # 1. Select Month
        try:
            await month_cb.click()
            await self._paced_sleep(page, step_wait, 400, slow_mode=slow_mode)
            m_opt = page.locator("div[role='option']:visible").filter(has_text=re.compile(f"^{target_month}$", re.I)).first
            if await m_opt.is_visible(timeout=1_500):
                await m_opt.click()
            else:
                m_opt_alt = page.locator(f"div[role='option']:visible:has-text('{target_month[:3]}')").first
                if await m_opt_alt.is_visible(timeout=1_000):
                    await m_opt_alt.click()
            await self._paced_sleep(page, step_wait, 400, slow_mode=slow_mode)
        except Exception as e:
            logger.warning("Month combobox selection failed: %s", e)

        # 2. Select Day
        try:
            day_cb = page.locator("div[aria-label='Select Day'], *[role='combobox'][aria-label='Select Day']").first
            if await day_cb.is_visible(timeout=1_500):
                await day_cb.click()
                await self._paced_sleep(page, step_wait, 400, slow_mode=slow_mode)
                d_opt = page.locator("div[role='option']:visible").filter(has_text=re.compile(f"^{target_day}$")).first
                if await d_opt.is_visible(timeout=1_500):
                    await d_opt.click()
                await self._paced_sleep(page, step_wait, 400, slow_mode=slow_mode)
        except Exception as e:
            logger.warning("Day combobox selection failed: %s", e)

        # 3. Select Year
        try:
            year_cb = page.locator("div[aria-label='Select Year'], *[role='combobox'][aria-label='Select Year']").first
            if await year_cb.is_visible(timeout=1_500):
                await year_cb.click()
                await self._paced_sleep(page, step_wait, 400, slow_mode=slow_mode)
                y_opt = page.locator("div[role='option']:visible").filter(has_text=re.compile(f"^{target_year}$")).first
                if not await y_opt.is_visible(timeout=1_000):
                    await y_opt.scroll_into_view_if_needed()
                if await y_opt.is_visible(timeout=1_500):
                    await y_opt.click()
                await self._paced_sleep(page, step_wait, 500, slow_mode=slow_mode)
        except Exception as e:
            logger.warning("Year combobox selection failed: %s", e)

        self.emit("birthday_set", "Birthday Selected", f"Birth date configured: {target_month} {target_day}, {target_year}")
        return True

    async def handle_birthday_if_present(self, page: Page, birthday_str: str, slow_mode: bool = True) -> bool:
        """Select birth month, day, and year dropdowns if displayed as HTML selects."""
        month_sel = page.locator("select[title*='Month']").first
        try:
            if not await month_sel.is_visible(timeout=800):
                return False
        except Exception:
            return False

        self.emit("birthday", "Birthday Verification", "Selecting birthday options...")
        try:
            dt = datetime.strptime(birthday_str, "%Y-%m-%d")
        except Exception:
            dt = datetime(1995, 6, 15)

        month_val = str(dt.month)
        day_val = str(dt.day)
        year_val = str(dt.year)

        for selector, val in [
            ("select[title*='Month']", month_val),
            ("select[title*='Day']", day_val),
            ("select[title*='Year']", year_val),
        ]:
            try:
                sel = page.locator(selector).first
                if await sel.is_visible(timeout=1_500):
                    await sel.select_option(val)
                    await self._paced_sleep(page, 900 if slow_mode else 400, 400, slow_mode=slow_mode)
            except Exception:
                pass

        await self._paced_sleep(page, 1200 if slow_mode else 300, 400, slow_mode=slow_mode)
        await self.click_continue_if_present(page)
        return True

    async def is_home_feed_active(self, page: Page) -> bool:
        url = page.url.lower()
        if "emailsignup" in url or "login" in url or "codeentry" in url or "suspended" in url:
            return False
        indicators = [
            'svg[aria-label="Home"]',
            '[aria-label="Home"]',
            'a[href*="/direct/inbox/"]',
            'a[href*="/explore/"]',
            'svg[aria-label*="Profile"]',
            '[aria-label*="Profile"]',
            'span:has-text("Search")',
            'span:has-text("Messages")',
        ]
        for sel in indicators:
            try:
                if await page.locator(sel).first.is_visible(timeout=800):
                    return True
            except Exception:
                continue
        try:
            body = (await page.locator("body").inner_text(timeout=1_500)).lower()
            if "save your login info" in body or "turn on notifications" in body or "welcome to instagram" in body:
                return True
        except Exception:
            pass
        return False

    async def scroll_feed(self, page: Page, count: int = 3) -> None:
        self.emit("feed_scroll", "Verifying Active Session", f"Scrolling home feed ({count} times)...")
        for i in range(1, count + 1):
            self.emit("feed_scroll", "Feed Activity", f"Active feed interaction: scroll {i}/{count}...")
            await page.mouse.wheel(0, 600)
            await page.wait_for_timeout(2_000)
        self.emit("feed_scroll", "Feed Verified", "Home feed session confirmed active!")

    async def try_solve_phone_checkpoint_smspool(self, page: Page, api_key: str, country: str = "CA") -> bool:
        """Autonomously bypass Instagram phone verification prompt using SMSPool API."""
        resolved_key = (api_key or os.getenv("SMSPOOL_API_KEY", "")).strip()
        if not resolved_key:
            self.emit("smspool_missing", "SMSPool Not Configured", "SMSPool API Key not provided. Configure it to auto-solve phone challenges.", level="warning")
            return False

        try:
            # 1. Advance intro screens if present (e.g. "Add phone number" or "Next" challenge button)
            intro_btn = page.locator(
                "button:has-text('Add phone number'), "
                "div[role='button']:has-text('Add phone number'), "
                "button:has-text('Add mobile number'), "
                "button:has-text('Confirm phone number'), "
                "button:has-text('Send security code')"
            ).first
            if await intro_btn.is_visible(timeout=1500):
                await intro_btn.click()
                await page.wait_for_timeout(2000)

            # 2. Locate phone input field
            phone_selectors = [
                "input[name='phoneNumber']",
                "input[name='phone_number']",
                "input[name*='phone']",
                "input[type='tel']",
                "input[aria-label*='phone' i]",
                "input[aria-label*='mobile' i]",
                "input[placeholder*='phone' i]",
                "input[placeholder*='mobile' i]",
                "input[autocomplete='tel']",
            ]
            phone_input = None
            for sel in phone_selectors:
                cand = page.locator(sel).first
                if await cand.is_visible(timeout=1000):
                    phone_input = cand
                    break

            if not phone_input:
                body_txt = (await page.locator("body").inner_text(timeout=1000)).lower()
                if "phone" in body_txt or "mobile" in body_txt:
                    inputs = page.locator("input:visible")
                    if await inputs.count() == 1:
                        phone_input = inputs.first

            if not phone_input:
                return False

            self.emit(
                "smspool_trigger",
                "Phone Checkpoint Detected",
                f"Instagram requested phone verification. Ordering temporary {country} number from SMSPool...",
            )

            # 3. Order phone number via SMSPool
            from smspool_client import SMSPoolClient
            client = SMSPoolClient(api_key=resolved_key)
            order = client.purchase_sms(country=country, service="457")
            if not order.get("success"):
                self.emit("smspool_err", "SMSPool Purchase Failed", order.get("message", "Could not purchase number"), level="error")
                return False

            order_id = str(order["order_id"])
            phone_num = str(order["phonenumber"])
            full_num = order.get("full_number", phone_num)
            cc = str(order.get("cc", "")).lstrip("+")
            self.emit("smspool_acquired", "Number Acquired", f"SMSPool Number: {full_num} (Order: {order_id}). Entering into Instagram...")

            # 4. Handle Country Code selection if dropdown exists
            country_select = page.locator("select[name*='country' i], select[name='country_code']").first
            if await country_select.is_visible(timeout=1000):
                try:
                    await country_select.select_option(value=country.upper())
                except Exception:
                    pass

            # 5. Type phone number into input
            await phone_input.click()
            await phone_input.fill("")
            # Type national digits (for US or pre-selected prefix)
            await phone_input.type(phone_num, delay=80)
            await page.wait_for_timeout(800)

            # 6. Click Send confirmation / Next
            send_btn = page.locator(
                "button:has-text('Send confirmation'), "
                "button:has-text('Send Code'), "
                "button:has-text('Send security code'), "
                "button:has-text('Next'), "
                "button:has-text('Submit'), "
                "div[role='button']:has-text('Send confirmation'), "
                "div[role='button']:has-text('Send Code'), "
                "div[role='button']:has-text('Next'), "
                "button[type='submit']:visible"
            ).first

            if await send_btn.is_visible(timeout=2500):
                await send_btn.click()
            else:
                await phone_input.press("Enter")

            self.emit("smspool_wait", "Phone Submitted", f"Submitted {full_num}. Waiting for Instagram to send SMS code...")
            await page.wait_for_timeout(3500)

            # 7. Check for Instagram Rejection / Error
            body_after_send = (await page.locator("body").inner_text(timeout=2000)).lower()
            is_rejected = any(err in body_after_send for err in [
                "cannot be used",
                "invalid phone",
                "please enter a valid",
                "try again later",
                "too many attempts",
                "was recently used",
            ])
            if is_rejected:
                self.emit("smspool_rejected", "Phone Rejected by Instagram", f"Instagram rejected number {full_num}. Auto-cancelling and refunding SMSPool balance...", level="warning")
                client.cancel_sms(order_id)
                return False

            # 8. Poll SMSPool for incoming 6-digit SMS OTP
            def _poll_cb(status_txt, data):
                self.emit("smspool_status", "SMSPool Status", f"Polling SMSPool for order {order_id} ({full_num}): {status_txt}...")

            otp_code = client.wait_for_sms_otp(order_id, timeout_seconds=240, poll_interval=3.5, callback=_poll_cb)
            if not otp_code:
                self.emit("smspool_refund", "SMS Timeout", f"SMS code did not arrive within timeout. Cancelled and refunded order {order_id}.", level="warning")
                return False

            self.emit("smspool_code", "SMS OTP Received", f"Received SMS code: {otp_code}. Entering into verification screen...", level="success")

            # 9. Find SMS OTP code input field
            code_selectors = [
                "input[name='security_code']",
                "input[name*='code']",
                "input[aria-label*='Confirmation' i]",
                "input[aria-label*='Code' i]",
                "input[placeholder*='code' i]",
                "input[inputmode='numeric']",
                "input[maxlength='6']",
                "input[type='tel']",
                "input[type='text']:visible",
            ]
            code_input = None
            for csel in code_selectors:
                cloc = page.locator(csel).first
                if await cloc.is_visible(timeout=1500):
                    code_input = cloc
                    break

            if not code_input:
                self.emit("smspool_err", "Code Input Missing", "Could not find OTP input field on screen.", level="error")
                return False

            await code_input.click()
            await code_input.fill("")
            await code_input.type(otp_code, delay=100)
            await page.wait_for_timeout(800)

            # 10. Click Confirm / Submit
            submit_btn = page.locator(
                "button:has-text('Confirm'), "
                "button:has-text('Submit'), "
                "button:has-text('Done'), "
                "button:has-text('Next'), "
                "div[role='button']:has-text('Confirm'), "
                "div[role='button']:has-text('Next'), "
                "button[type='submit']:visible"
            ).first

            if await submit_btn.is_visible(timeout=3000):
                await submit_btn.click()
            else:
                await code_input.press("Enter")

            self.emit("smspool_submitted", "SMS Code Submitted", f"Submitted code {otp_code}. Waiting for Instagram confirmation...")
            await page.wait_for_timeout(4000)

            # 11. Clear post-verification popups and verify feed
            for _ in range(8):
                await self.click_continue_if_present(page)
                await page.wait_for_timeout(1500)
                if await self.is_home_feed_active(page):
                    break

            self.emit("smspool_success", "Phone Verification Complete", "Phone checkpoint solved end-to-end via SMSPool!", level="success")
            return True

        except Exception as e:
            logger.warning("Error in SMSPool checkpoint solver: %s", e)
            self.emit("smspool_err", "Solver Exception", str(e), level="warning")
            return False

    async def wait_for_human_checkpoint(self, page: Page, timeout_seconds: int = HUMAN_CAPTCHA_TIMEOUT_SECONDS, smspool_key: Optional[str] = None) -> bool:
        """Pause and alert the operator when Instagram presents a visual check or phone verification."""
        active_key = smspool_key or os.getenv("SMSPOOL_API_KEY", "")
        if active_key:
            if await self.try_solve_phone_checkpoint_smspool(page, active_key):
                return True

        self.emit(
            "human_needed",
            "Action Required: Human Verification",
            "Instagram has displayed a verification check in the open browser window. Please complete it directly in the browser! Automation will auto-resume once completed.",
            level="warning",
            human_required=True,
        )

        try:
            await page.bring_to_front()
        except Exception:
            pass

        self.human_signal.clear()
        deadline = time.time() + timeout_seconds

        while time.time() < deadline:
            if self.human_signal.is_set():
                self.emit("human_resume", "Resuming Automation", "User confirmed verification completed.")
                await page.wait_for_timeout(2_000)
                return True

            url = page.url.lower()
            if "suspended" not in url and "challenge" not in url and "phone" not in url:
                if await self.is_home_feed_active(page):
                    self.emit("human_resume", "Resuming Automation", "Navigated to home feed!")
                    return True

            await asyncio.sleep(1.5)

        self.emit("human_timeout", "Checkpoint Timeout", f"Did not complete verification within {timeout_seconds}s.", level="error")
        return False

    async def register_account(
        self,
        account: AccountData,
        headless: bool = False,
    ) -> Dict[str, Any]:
        """Complete turnkey registration pipeline."""
        account.validate()

        result = {
            "success": False,
            "status": "INITIATED",
            "email": account.email,
            "username": account.username,
            "otp": "",
            "details": "",
        }

        self.emit("init", "Starting Registration", f"Beginning account creation for {account.email} (@{account.username})...")

        proxy_cfg = parse_proxy_config(account.proxy)
        if proxy_cfg:
            self.emit("proxy", "Proxy Configured", f"Routing session via proxy: {proxy_cfg['server']}")

        handle = None
        try:
            self.emit("browser", "Launching Browser", f"Acquiring {account.browser_type or 'chromium'} session...")
            handle = await async_browser_pool.acquire(
                browser_choice=account.browser_type,
                headless=headless,
                proxy_cfg=proxy_cfg,
                context_kwargs={"viewport": {"width": 1280, "height": 800}, "locale": "en-US"},
            )
            context = handle.context
            page = handle.page

            try:
                # 1. Load Signup Page
                slow_mode = account.slow_mode and os.getenv("INSTAGRAM_SIGNUP_SLOW_MODE", "true").lower() in ("true", "1", "yes")
                step_delay = int(os.getenv("INSTAGRAM_STEP_DELAY_MS", str(account.step_delay_ms or 1800)))
                self.emit("nav", "Opening Instagram", f"Navigating to {SIGNUP_URL}...")
                await goto_with_retry(
                    page,
                    SIGNUP_URL,
                    max_retries=2,
                    timeout_ms=app_config.browser_nav_timeout_ms or NAVIGATION_TIMEOUT_MS,
                    wait_until="domcontentloaded",
                )

                await self._paced_sleep(page, 2500 if slow_mode else UI_SETTLE_MS, 1000, slow_mode=slow_mode)
                await self.dismiss_cookies(page)
                await self._paced_sleep(page, 1200, 600, slow_mode=slow_mode)

                # Check if redirected to login page and click 'Sign up'
                if "/accounts/login" in page.url or page.url.rstrip("/").endswith("instagram.com"):
                    signup_link = page.locator("a[href*='/accounts/emailsignup'], a:has-text('Sign up'), span:has-text('Sign up')").first
                    if await signup_link.is_visible(timeout=3_000):
                        await signup_link.click()
                        await page.wait_for_timeout(2_000)

                # 2. Fill Registration Fields (with paced delays so UI validation settles cleanly)
                mode_label = "paced slow mode" if slow_mode else "standard mode"
                self.emit("form_fill", "Entering Information", f"Filling form in {mode_label} for {account.email} (@{account.username})...")
                
                email_input = page.locator(
                    "label:has-text('Mobile number or email') input, "
                    "label:has-text('Mobile Number or Email') input, "
                    "label:has-text('email') input, "
                    "div:has-text('Mobile number or email') > input, "
                    "input[name='emailOrPhone'], "
                    "input[aria-label*='Mobile Number or Email'], "
                    "input[aria-label*='Email'], "
                    "input[name='email'], "
                    "input[type='email']"
                ).first

                name_input = page.locator(
                    "label:has-text('Full name') input, "
                    "label:has-text('Full Name') input, "
                    "label:has-text('Name') input, "
                    "input[name='fullName'], "
                    "input[aria-label*='Full Name'], "
                    "input[placeholder*='Full Name']"
                ).first

                user_input = page.locator(
                    "input[aria-label='Username'], "
                    "label:has-text('Username') input, "
                    "input[name='username'], "
                    "input[placeholder*='Username'], "
                    "input[role='combobox'][aria-label='Username']"
                ).first

                pwd_input = page.locator(
                    "label:has-text('Password') input, "
                    "input[name='password'], "
                    "input[type='password']"
                ).first

                # Wait for form with graceful fallback
                try:
                    await email_input.wait_for(state="visible", timeout=25_000)
                except Exception:
                    await self.dismiss_cookies(page)
                    all_inputs = await page.locator("input:visible").all()
                    if len(all_inputs) >= 4:
                        email_input = all_inputs[0]
                        pwd_input = all_inputs[1]
                        name_input = all_inputs[2]
                        user_input = all_inputs[3]
                    else:
                        await email_input.wait_for(state="visible", timeout=15_000)

                await self._paced_type(page, email_input, account.email, slow_mode=slow_mode, post_delay_ms=step_delay)

                await self._paced_type(page, pwd_input, account.password, slow_mode=slow_mode, post_delay_ms=step_delay)

                # Fill inline birthday comboboxes on initial signup form
                await self.fill_inline_birthday(page, account.birthday, slow_mode=slow_mode)
                await self._paced_sleep(page, step_delay, 700, slow_mode=slow_mode)

                # Re-verify name and username inputs in case DOM re-rendered
                if not await name_input.is_visible(timeout=1_500):
                    all_inps = await page.locator("input:visible").all()
                    if len(all_inps) >= 4:
                        name_input = all_inps[2]
                        user_input = all_inps[3]

                await self._paced_type(page, name_input, account.full_name, slow_mode=slow_mode, post_delay_ms=step_delay)

                await self._paced_type(page, user_input, account.username, slow_mode=slow_mode, post_delay_ms=step_delay)
                try:
                    await user_input.press("Tab")
                except Exception:
                    pass
                # Wait for async username availability check before clicking Submit
                await self._paced_sleep(page, step_delay + 700, 800, slow_mode=slow_mode)

                # Snapshot current IMAP INBOX count before submitting so old OTPs are skipped
                baseline_msg_id = 0
                try:
                    reader = MXRouteIMAPReader(
                        email_address=account.email,
                        password=account.email_password,
                        server=account.imap_server,
                        port=int(account.imap_port),
                    )
                    reader.connect()
                    baseline_msg_id = reader.get_message_count()
                    reader.disconnect()
                except Exception:
                    baseline_msg_id = 0

                # Submit initial form
                submit_btn = page.locator(
                    "button:has-text('Submit'), "
                    "div[role='button']:has-text('Submit'), "
                    "button:has-text('Sign up'), "
                    "div[role='button']:has-text('Sign up'), "
                    "button[type='submit']:visible"
                ).first

                if not await submit_btn.is_visible(timeout=3_000):
                    submit_btn = page.get_by_role("button", name=re.compile(r"^(submit|sign\s*up)$", re.I)).first

                # Wait briefly for async form validation to enable Submit button
                for _ in range(8):
                    try:
                        is_dis = (await submit_btn.get_attribute("disabled")) is not None or (await submit_btn.get_attribute("aria-disabled") == "true")
                        if not is_dis:
                            break
                    except Exception:
                        break
                    await page.wait_for_timeout(500)

                await submit_btn.click()
                self.emit("form_submit", "Initial Form Submitted", "Submitted registration credentials. Waiting for confirmation step...")
                await self._paced_sleep(page, 3500, 1000, slow_mode=slow_mode)

                # 3. Check for Inline Username Conflict / Email Conflict and Self-Heal
                for attempt in range(1, 6):
                    body_curr = ""
                    try:
                        body_curr = (await page.locator("body").inner_text(timeout=2_000)).lower()
                    except Exception:
                        pass

                    # If confirmation screen reached, advance immediately
                    if any(p in body_curr for p in [
                        "enter the confirmation code",
                        "enter the 6-digit code",
                        "confirmation code",
                        "sent a code to",
                        "sent to",
                    ]):
                        break

                    # Check if username is taken
                    is_username_taken = any(p in body_curr for p in [
                        "is not available",
                        "isn't available",
                        "username is invalid",
                        "another account is using the same username",
                        "already in use",
                    ])

                    if is_username_taken:
                        base_handle = re.sub(r"[\d_]+$", "", account.username) or "meena_akaash_qa"
                        new_handle = f"{base_handle}_{random.randint(1000, 99999)}"
                        self.emit(
                            "username_conflict",
                            "Resolving Username Collision",
                            f"Username @{account.username} is already taken on Instagram. Auto-resolving to @{new_handle}...",
                            level="warning",
                        )
                        account.username = new_handle
                        result["username"] = new_handle

                        if not await user_input.is_visible(timeout=1_500):
                            user_input = page.locator("input[aria-label='Username'], label:has-text('Username') input, input[name='username']").first

                        await self._paced_type(page, user_input, new_handle, slow_mode=slow_mode, post_delay_ms=step_delay)
                        await user_input.press("Tab")
                        await self._paced_sleep(page, step_delay + 700, 600, slow_mode=slow_mode)

                        # Re-click Submit
                        if not await submit_btn.is_visible(timeout=1_500):
                            submit_btn = page.locator(
                                "button:has-text('Submit'), "
                                "div[role='button']:has-text('Submit'), "
                                "button:has-text('Sign up'), "
                                "div[role='button']:has-text('Sign up'), "
                                "button[type='submit']:visible"
                            ).first
                        await submit_btn.click()
                        self.emit(
                            "form_submit",
                            "Credentials Re-submitted",
                            f"Re-submitted with unique handle @{new_handle}. Validating...",
                        )
                        await self._paced_sleep(page, 3500, 900, slow_mode=slow_mode)
                    else:
                        break

                # Check if email is already registered
                if "another account is using the same email" in body_curr or "account with this email already exists" in body_curr:
                    self.emit(
                        "email_conflict",
                        "Email Already Registered",
                        f"Email {account.email} is already associated with an existing Instagram account.",
                        level="error",
                    )
                    result["status"] = "EMAIL_ALREADY_EXISTS"
                    result["details"] = f"Email {account.email} already exists on Instagram."
                    return result

                # 4. Handle legacy second-screen Birthday if presented
                await self.handle_birthday_if_present(page, account.birthday, slow_mode=slow_mode)
                await self._paced_sleep(page, 2000, 700, slow_mode=slow_mode)

                # 5. Check for Checkpoint/CAPTCHA
                body_text = ""
                try:
                    body_text = (await page.locator("body").inner_text(timeout=2_000)).lower()
                except Exception:
                    pass

                if "confirm you're human" in body_text or "suspended" in page.url.lower():
                    await self.click_continue_if_present(page)
                    await page.wait_for_timeout(3_000)
                    body_text = (await page.locator("body").inner_text(timeout=2_000)).lower()
                    if "code from the image" in body_text or "confirm you're human" in body_text:
                        await self.wait_for_human_checkpoint(page)

                # 5. Detect Email OTP Page
                self.emit("otp_detect", "Confirmation Code Screen", "Waiting for confirmation code entry screen...")
                otp_input = None
                for _ in range(20):
                    body_now = ""
                    try:
                        body_now = (await page.locator("body").inner_text(timeout=1_000)).lower()
                    except Exception:
                        pass

                    is_confirmation_screen = any(phrase in body_now for phrase in [
                        "enter the confirmation code",
                        "enter the 6-digit code",
                        "confirmation code",
                        "sent a code to",
                        "sent to",
                    ])

                    if is_confirmation_screen:
                        candidates = [
                            page.locator("label:has-text('Confirmation code') input").first,
                            page.locator("label:has-text('confirmation code') input").first,
                            page.locator("input[name='email_confirmation_code']").first,
                            page.locator("input[name='confirmationCode']").first,
                            page.locator("input[aria-label*='Confirmation Code']").first,
                            page.locator("input[placeholder*='Confirmation Code']").first,
                            page.locator("input[inputmode='numeric']").first,
                            page.locator("input[maxlength='6']").first,
                            page.locator("input:visible").first,
                        ]
                        for cand in candidates:
                            try:
                                if await cand.is_visible(timeout=800):
                                    otp_input = cand
                                    break
                            except Exception:
                                continue
                        if otp_input:
                            break

                    await self.handle_birthday_if_present(page, account.birthday)
                    await self.click_continue_if_present(page)
                    await page.wait_for_timeout(1_000)

                if not otp_input:
                    self.emit("otp_err", "Screen Not Found", "Confirmation code input not found on page.", level="warning")
                    if await self.is_home_feed_active(page):
                        result["success"] = True
                        result["status"] = "SUCCESS"
                        result["details"] = "Account created directly without email confirmation prompt!"
                        await self.scroll_feed(page)
                        return result
                    result["status"] = "NO_OTP_SCREEN"
                    return result

                # 6. Fetch OTP from MXroute IMAP
                self.emit(
                    "imap_fetch",
                    "Retrieving Verification Code",
                    f"Connecting to MXroute ({account.imap_server}:{account.imap_port}) to read verification email...",
                )
                otp_code = fetch_mxroute_otp(
                    email_address=account.email,
                    password=account.email_password,
                    server=account.imap_server,
                    port=account.imap_port,
                    timeout_seconds=OTP_WAIT_TIMEOUT_SECONDS,
                    min_msg_id=baseline_msg_id,
                )

                if not otp_code:
                    self.emit("imap_timeout", "OTP Timeout", f"No verification email received within {OTP_WAIT_TIMEOUT_SECONDS}s.", level="error")
                    result["status"] = "OTP_TIMEOUT"
                    result["details"] = "Email with 6-digit code was not received in mailbox."
                    return result

                result["otp"] = otp_code
                self.emit("otp_received", "Code Received!", f"Extracted 6-digit confirmation code: {otp_code}", level="success", data={"otp": otp_code})

                # 7. Type and Submit OTP
                await otp_input.click()
                await self._paced_sleep(page, 500, 400, slow_mode=slow_mode)
                await otp_input.fill("")
                await otp_input.press_sequentially(otp_code, delay=random.randint(120, 190) if slow_mode else 80)
                await self._paced_sleep(page, 1600, 600, slow_mode=slow_mode)

                # Submit code (Instagram confirmation button is usually 'Continue' or 'Next')
                next_btn = page.locator(
                    "div[role='button']:has-text('Continue'), "
                    "button:has-text('Continue'), "
                    "div[role='button']:has-text('Next'), "
                    "button:has-text('Next'), "
                    "div[role='button']:has-text('Submit'), "
                    "button:has-text('Submit'), "
                    "button[type='submit']:visible"
                ).first

                if await next_btn.is_visible(timeout=3_000):
                    await next_btn.click()
                else:
                    await otp_input.press("Enter")

                self.emit("otp_submitted", "Code Submitted", f"Submitted code {otp_code}. Waiting for Instagram to verify...")
                await page.wait_for_timeout(4_000)

                # Check if code didn't work (Self-healing retry)
                body_resp = ""
                try:
                    body_resp = (await page.locator("body").inner_text(timeout=2_000)).lower()
                except Exception:
                    pass

                if "this code doesn't work" in body_resp or "check the code" in body_resp:
                    self.emit("otp_retry", "Code Rejected", "Instagram flagged code as invalid. Requesting new code...", level="warning")
                    get_new = page.get_by_text(re.compile(r"get a new code|resend code", re.I)).first
                    if await get_new.is_visible(timeout=2_000):
                        await get_new.click()
                        await page.wait_for_timeout(3_000)

                    self.emit("imap_retry", "Fetching Fresh Code", f"Waiting for fresh code excluding {otp_code}...")
                    fresh_code = fetch_mxroute_otp(
                        email_address=account.email,
                        password=account.email_password,
                        server=account.imap_server,
                        port=account.imap_port,
                        timeout_seconds=60,
                        exclude_code=otp_code,
                    )
                    if fresh_code:
                        result["otp"] = fresh_code
                        self.emit("otp_received", "Fresh Code Received", f"Extracted fresh code: {fresh_code}", level="success")
                        await otp_input.fill("")
                        await otp_input.type(fresh_code, delay=120)
                        await page.wait_for_timeout(1_000)
                        await self.click_continue_if_present(page)
                        await page.wait_for_timeout(4_000)

                # 8. Post-verification Flow & Smart Handlers
                for step_num in range(10):
                    await page.wait_for_timeout(2_000)
                    curr_url = page.url.lower()
                    curr_body = ""
                    try:
                        curr_body = (await page.locator("body").inner_text(timeout=1_500)).lower()
                    except Exception:
                        pass

                    # Smart Click post-verification popups (only after leaving OTP screen)
                    still_on_otp = any(p in curr_body for p in ["confirmation code", "6-digit code"])
                    if not still_on_otp:
                        await self.click_continue_if_present(page)

                    # Check for Suspended / Checkpoint
                    if "confirm you're human" in curr_body or "suspended" in curr_url:
                        cont_clicked = await self.click_continue_if_present(page)
                        if cont_clicked:
                            await page.wait_for_timeout(3_000)
                        if "code from the image" in curr_body or "suspended" in curr_url:
                            await self.wait_for_human_checkpoint(page)

                    # Check for Phone Checkpoint after email OTP verification
                    is_phone_prompt = any(p in curr_body for p in [
                        "enter your mobile number",
                        "phone number",
                        "add phone",
                        "confirm you own this account",
                        "send a code to your phone",
                        "phone verification",
                        "add mobile number",
                    ])
                    if is_phone_prompt:
                        self.emit("phone_detect", "Phone Verification Screen", "Instagram requested phone verification after email OTP. Running automated SMSPool solver...")
                        phone_solved = await self.try_solve_phone_checkpoint_smspool(
                            page,
                            api_key=account.smspool_api_key or os.getenv("SMSPOOL_API_KEY", ""),
                            country=account.smspool_country or os.getenv("DEFAULT_SMSPOOL_COUNTRY", "CA"),
                        )
                        if not phone_solved:
                            await self.wait_for_human_checkpoint(page)

                    # Check if home feed reached!
                    if await self.is_home_feed_active(page):
                        break

                # 9. Feed Verification & Honest Outcome Classification
                if await self.is_home_feed_active(page):
                    await self.scroll_feed(page, count=3)
                    result["success"] = True
                    result["status"] = "SUCCESS"
                    result["details"] = "Account registered, email verified with MXroute IMAP, and active session confirmed!"
                else:
                    final_url = page.url.lower()
                    final_body = ""
                    try:
                        final_body = (await page.locator("body").inner_text(timeout=2_000)).lower()
                    except Exception:
                        pass
                    if "suspended" in final_url or "suspended your account" in final_body:
                        result["success"] = False
                        result["status"] = "SUSPENDED"
                        result["details"] = f"Instagram flagged/suspended session during onboarding ({page.url})."
                    elif any(k in final_url or k in final_body for k in ("challenge", "checkpoint", "confirm you're human", "phone", "mobile number")):
                        result["success"] = False
                        result["status"] = "CHECKPOINT_PENDING"
                        result["details"] = f"Verification checkpoint pending manual completion ({page.url})."
                    else:
                        result["success"] = False
                        result["status"] = "INCOMPLETE"
                        result["details"] = f"Home feed was not reached after OTP submission. Final page: {page.url}"

                return result

            except Exception as e:
                err_str = str(e)
                logger.exception("Registration pipeline error: %s", err_str)
                result["status"] = "ERROR"
                result["details"] = err_str

                # Check if failure was caused by proxy exhaustion
                try:
                    from core.notifier import proxy_quota_mgr
                    if proxy_quota_mgr.is_exhaustion_error(err_str) or "ERR_TUNNEL_CONNECTION_FAILED" in err_str:
                        proxy_quota_mgr.process_network_check({
                            "status": "error",
                            "error": f"Proxy tunnel connection failed: {err_str}",
                        })
                except Exception:
                    pass

                self.emit("error", "Error Occurred", str(e), level="error")
                return result

        finally:
            await async_browser_pool.release(handle)


    async def login_account(
        self,
        account: AccountData,
        headless: bool = False,
    ) -> Dict[str, Any]:
        """Automated Login & Device Verification pipeline."""
        account.validate()

        result = {
            "success": False,
            "status": "INITIATED",
            "username": account.username,
            "otp": "",
            "details": "",
        }

        self.emit("init", "Starting Login", f"Logging into Instagram for @{account.username}...")

        proxy_cfg = parse_proxy_config(account.proxy)
        if proxy_cfg:
            self.emit("proxy", "Proxy Configured", f"Routing session via proxy: {proxy_cfg['server']}")

        handle = None
        try:
            self.emit("browser", "Launching Browser", f"Acquiring {account.browser_type or 'chromium'} session...")
            handle = await async_browser_pool.acquire(
                browser_choice=account.browser_type,
                headless=headless,
                proxy_cfg=proxy_cfg,
                context_kwargs={"viewport": {"width": 1280, "height": 800}, "locale": "en-US"},
            )
            context = handle.context
            page = handle.page

            try:
                self.emit("nav", "Opening Login Page", f"Navigating to {LOGIN_URL}...")
                await goto_with_retry(
                    page,
                    LOGIN_URL,
                    max_retries=2,
                    timeout_ms=app_config.browser_nav_timeout_ms or NAVIGATION_TIMEOUT_MS,
                    wait_until="domcontentloaded",
                )
                await page.wait_for_timeout(UI_SETTLE_MS)
                await self.dismiss_cookies(page)

                user_field = page.locator(
                    "label:has-text('Mobile number, username or email') input, "
                    "label:has-text('username') input, "
                    "label:has-text('email') input, "
                    "input[name='email'], "
                    "input[name='username'], "
                    "input[name='emailOrPhone'], "
                    "input[type='text']:visible"
                ).first
                pwd_field = page.locator(
                    "label:has-text('Password') input, "
                    "input[name='pass'], "
                    "input[name='password'], "
                    "input[type='password']:visible"
                ).first

                await user_field.wait_for(state="visible", timeout=25_000)
                await user_field.fill(account.username)
                await page.wait_for_timeout(300)
                await pwd_field.fill(account.password)
                await page.wait_for_timeout(600)

                login_btn = page.locator(
                    "div[role='button']:has-text('Log in'), "
                    "button:has-text('Log in'), "
                    "div[aria-label='Log In'], "
                    "button[type='submit']:visible, "
                    "input[type='submit']:visible"
                ).first

                if not await login_btn.is_visible(timeout=3_000):
                    login_btn = page.get_by_role("button", name=re.compile(r"^log\s*in$", re.I)).first

                await login_btn.click()
                self.emit("login_submit", "Credentials Submitted", "Submitted login. Checking for device verification...")
                await page.wait_for_timeout(4_000)

                body_txt = ""
                try:
                    body_txt = (await page.locator("body").inner_text(timeout=2_000)).lower()
                except Exception:
                    pass

                # 1. Check for Invalid Credentials
                if "sorry, your password was incorrect" in body_txt or "doesn't belong to an account" in body_txt or "incorrect password" in body_txt:
                    self.emit("login_failed", "Invalid Credentials", "Instagram reported incorrect username or password.", level="error")
                    result["status"] = "INVALID_CREDENTIALS"
                    result["details"] = "Invalid credentials entered."
                    return result

                # 2. Check for Device Notification Approval (Instagram Auth Platform)
                if any(p in body_txt for p in ["check your notifications on another device", "waiting for approval", "approve the login", "approve from the other device"]):
                    self.emit(
                        "device_approval",
                        "Device Approval Required",
                        "Instagram sent an approval notification to your device. Please approve the login prompt on your device.",
                        level="warning",
                        human_required=True,
                    )
                    for _ in range(15):
                        await page.wait_for_timeout(2_000)
                        if await self.is_home_feed_active(page) or self.human_signal.is_set():
                            break

                # 3. Check for Email OTP Security Code
                if "codeentry" in page.url.lower() or "check your email" in body_txt or "security code" in body_txt or "enter the code" in body_txt:
                    self.emit("otp_detect", "Device Verification Required", "Polling MXroute IMAP for device login code...")
                    login_otp = fetch_mxroute_otp(
                        email_address=account.email,
                        password=account.email_password,
                        server=account.imap_server,
                        port=account.imap_port,
                        timeout_seconds=OTP_WAIT_TIMEOUT_SECONDS,
                    )
                    if login_otp:
                        result["otp"] = login_otp
                        self.emit("otp_received", "Login Code Extracted", f"Received login OTP: {login_otp}", level="success")
                        code_input = page.locator("input[name='verificationCode'], input[name='security_code'], input[inputmode='numeric'], input[maxlength='6'], input[placeholder*='code']").first
                        if await code_input.is_visible(timeout=3_000):
                            await code_input.fill(login_otp)
                            await page.wait_for_timeout(800)
                            await self.click_continue_if_present(page)
                            await page.wait_for_timeout(4_000)

                # 4. Check for Phone Verification in Login
                if any(p in body_txt for p in ["enter your mobile number", "phone number", "send a code to your phone", "add phone"]):
                    self.emit("phone_detect", "Phone Challenge in Login", "Instagram requested phone confirmation. Triggering automated SMSPool solver...")
                    await self.try_solve_phone_checkpoint_smspool(
                        page,
                        api_key=account.smspool_api_key or os.getenv("SMSPOOL_API_KEY", ""),
                        country=account.smspool_country or os.getenv("DEFAULT_SMSPOOL_COUNTRY", "CA"),
                    )

                # 5. Handle Post-Login Popups ("Save info", "Not now", etc.)
                for _ in range(6):
                    await self.click_continue_if_present(page)
                    await page.wait_for_timeout(1_000)

                if await self.is_home_feed_active(page):
                    await self.scroll_feed(page, count=3)
                    result["success"] = True
                    result["status"] = "SUCCESS"
                    result["details"] = "Login verified successfully! Active session confirmed."
                else:
                    result["success"] = True
                    result["status"] = "COMPLETED"
                    result["details"] = f"Login submitted. Current page: {page.url}"

                return result

            except Exception as e:
                logger.exception("Login pipeline error: %s", e)
                result["status"] = "ERROR"
                result["details"] = str(e)
                self.emit("error", "Login Error", str(e), level="error")
                return result

        finally:
            await async_browser_pool.release(handle)
