#!/usr/bin/env python3
"""Standardized Playwright Browser Manager (Official Chrome + Playwright Chromium).

Strict Compliance Guarantees:
  - Uses ONLY documented, supported Playwright launch and context configurations.
  - Zero stealth plugins, zero WebDriver concealment, zero UA/WebGL/canvas spoofing.
  - Records actual configured timezone (`timezone_id` or host timezone) without artificial matching.
  - Monitors crashes, disconnects, console errors, request failures, and /passport/ status codes.
  - Guarantees clean resource teardown with zero leaked browser processes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import subprocess
import time
from typing import Any, Dict, List, Optional

try:
    from .config import shared_config
    from .error_classifier import classify_verification_outcome, detect_attempt_limit_phrase, detect_captcha_phrase
    from .rate_limiter import RetryableNetworkError, SharedRateLimiter, parse_retry_after
    from .structured_logger import sanitize_har_file, sanitize_text, structured_logger
    from .telemetry import telemetry
except ImportError:
    from config import shared_config
    from error_classifier import classify_verification_outcome, detect_attempt_limit_phrase, detect_captcha_phrase
    from rate_limiter import RetryableNetworkError, SharedRateLimiter, parse_retry_after
    from structured_logger import sanitize_har_file, sanitize_text, structured_logger
    from telemetry import telemetry

CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
    os.path.expandvars("%LOCALAPPDATA%\\Google\\Chrome\\Application\\chrome.exe"),
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
)


def detect_supported_browsers() -> Dict[str, Dict[str, Any]]:
    """Checks installed Official Google Chrome and Playwright Chromium versions."""
    chrome_exe = next((p for p in CHROME_PATHS if os.path.isfile(p)), None)
    chrome_ver = None
    if chrome_exe:
        try:
            chrome_ver = subprocess.check_output([chrome_exe, "--version"], text=True, timeout=5).strip()
        except Exception:
            chrome_ver = "Installed"

    chromium_available = False
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            chromium_available = os.path.isfile(p.chromium.executable_path)
    except Exception:
        pass

    return {
        "chrome": {"available": bool(chrome_exe), "executable": chrome_exe, "version": chrome_ver},
        "chromium": {"available": chromium_available, "executable": "playwright-bundled", "version": "Playwright Chromium"},
    }


@dataclass
class BrowserRunTelemetry:
    page_loaded: bool = False
    final_url: str = ""
    actual_timezone: str = ""
    browser_engine: str = ""
    browser_version: str = ""
    crashed: bool = False
    disconnected: bool = False
    http_events: List[Dict[str, Any]] = field(default_factory=list)
    request_failures: List[Dict[str, Any]] = field(default_factory=list)
    console_errors: List[str] = field(default_factory=list)
    last_passport_status: Optional[int] = None
    last_passport_error_code: Optional[Any] = None
    last_passport_message: Optional[str] = None
    last_retry_after_sec: Optional[float] = None


class TikTokBrowserManager:
    """Lifecycle-managed Chrome / Playwright Chromium runner."""

    def __init__(
        self,
        engine: str = shared_config.browser_engine,
        headless: bool = shared_config.headless,
        proxy_cfg: Optional[Dict[str, Any]] = None,
        locale: str = shared_config.locale,
        timezone_id: Optional[str] = shared_config.timezone_id,
        user_data_dir: Optional[str] = None,
        nav_timeout_ms: Optional[int] = None,
        startup_timeout_ms: Optional[int] = None,
        dom_ready_timeout_ms: Optional[int] = None,
        api_response_timeout_ms: Optional[int] = None,
        operation_deadline_sec: Optional[float] = None,
    ):
        self.engine = (engine or "chrome").strip().lower()
        if self.engine not in ("chrome", "chromium"):
            self.engine = "chrome"
        self.headless = headless
        self.proxy_cfg = proxy_cfg
        self.locale = locale
        self.timezone_id = timezone_id
        self.user_data_dir = user_data_dir
        self.startup_timeout_ms = startup_timeout_ms or shared_config.timeouts.browser_startup_timeout_ms
        self.nav_timeout_ms = nav_timeout_ms or shared_config.timeouts.navigation_timeout_ms
        self.dom_ready_timeout_ms = dom_ready_timeout_ms or shared_config.timeouts.dom_ready_timeout_ms
        self.api_response_timeout_ms = api_response_timeout_ms or shared_config.timeouts.api_response_timeout_ms
        self.operation_deadline_sec = operation_deadline_sec or shared_config.timeouts.overall_operation_deadline_sec

        self._pw = None
        self._browser = None
        self._context = None
        self.page = None
        self.telemetry = BrowserRunTelemetry(browser_engine=self.engine)

    def _playwright_proxy(self) -> Optional[Dict[str, str]]:
        if not self.proxy_cfg or not self.proxy_cfg.get("server"):
            return None
        px = {"server": str(self.proxy_cfg["server"])}
        if self.proxy_cfg.get("username"):
            px["username"] = str(self.proxy_cfg["username"])
        if self.proxy_cfg.get("password"):
            px["password"] = str(self.proxy_cfg["password"])
        return px

    def start(self) -> Any:
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        launch_args = ["--no-default-browser-check", "--no-first-run"]
        launch_kwargs: Dict[str, Any] = {
            "headless": self.headless,
            "args": launch_args,
            "timeout": self.startup_timeout_ms,
        }
        pw_proxy = self._playwright_proxy()
        if pw_proxy:
            launch_kwargs["proxy"] = pw_proxy

        ctx_kwargs: Dict[str, Any] = {"locale": self.locale, "viewport": {"width": 1280, "height": 900}}
        if self.timezone_id:
            ctx_kwargs["timezone_id"] = self.timezone_id

        try:
            if self.engine == "chrome":
                try:
                    self._launch_target({**launch_kwargs, "channel": "chrome"}, ctx_kwargs)
                except Exception:
                    exe = next((p for p in CHROME_PATHS if os.path.isfile(p)), None)
                    if exe:
                        self._launch_target({**launch_kwargs, "executable_path": exe}, ctx_kwargs)
                    else:
                        self._launch_target(launch_kwargs, ctx_kwargs)
            else:
                self._launch_target(launch_kwargs, ctx_kwargs)

            ver = self._browser.version if self._browser else "persistent-context"
            self.telemetry.browser_version = str(ver)
            try:
                self.telemetry.actual_timezone = str(
                    self.page.evaluate("() => Intl.DateTimeFormat().resolvedOptions().timeZone")
                )
            except Exception:
                self.telemetry.actual_timezone = self.timezone_id or "unknown"

            self._attach_listeners()
            try:
                self.page.set_default_timeout(self.api_response_timeout_ms)
                self.page.set_default_navigation_timeout(self.nav_timeout_ms)
            except Exception:
                pass
            telemetry.record_browser_init(True, self.engine, ver)
            structured_logger.emit(
                "browser_initialized",
                message=f"Initialized {self.engine} ({ver})",
                engine=self.engine,
                version=ver,
                headless=self.headless,
                timezone=self.telemetry.actual_timezone,
                persistent=bool(self.user_data_dir),
                proxied=bool(pw_proxy),
            )
            return self.page
        except Exception as exc:
            telemetry.record_browser_init(False, self.engine)
            structured_logger.emit("browser_init_failed", level="ERROR", message=sanitize_text(str(exc)), engine=self.engine)
            self.close()
            raise

    def _launch_target(self, launch_kwargs: Dict[str, Any], ctx_kwargs: Dict[str, Any]) -> None:
        if self.user_data_dir:
            os.makedirs(self.user_data_dir, exist_ok=True)
            self._context = self._pw.chromium.launch_persistent_context(self.user_data_dir, **{**launch_kwargs, **ctx_kwargs})
            self.page = self._context.pages[0] if self._context.pages else self._context.new_page()
        else:
            self._browser = self._pw.chromium.launch(**launch_kwargs)
            self._context = self._browser.new_context(**ctx_kwargs)
            self.page = self._context.new_page()

    def _attach_listeners(self) -> None:
        if self._browser is not None:
            def _on_disc(*_args: Any) -> None:
                self.telemetry.disconnected = True
                telemetry.record_session_expiration()
                structured_logger.emit("browser_disconnected", level="WARNING", message="Browser disconnected unexpectedly")
            self._browser.on("disconnected", _on_disc)

        def _on_crash(*_args: Any) -> None:
            self.telemetry.crashed = True
            telemetry.record_session_expiration()
            structured_logger.emit("browser_crashed", level="ERROR", message="Page crashed")

        def _on_console(msg: Any) -> None:
            if msg.type in ("error", "warning"):
                entry = f"{msg.type}: {sanitize_text(msg.text)[:220]}"
                self.telemetry.console_errors.append(entry)
                if len(self.telemetry.console_errors) > 50:
                    self.telemetry.console_errors = self.telemetry.console_errors[-50:]

        def _on_req_fail(req: Any) -> None:
            telemetry.record_request_failure()
            item = {
                "method": req.method,
                "url": sanitize_text(req.url.split("?")[0])[:140],
                "failure": str(req.failure),
            }
            self.telemetry.request_failures.append(item)
            structured_logger.emit("network_request_failed", level="WARNING", message=item["failure"], **item)

        def _on_resp(resp: Any) -> None:
            try:
                status = int(resp.status)
                telemetry.record_http_status(status)
                url_clean = sanitize_text(resp.url.split("?")[0])[:140]
                is_passport = "/passport/" in url_clean
                if status >= 400 or is_passport or "/signup" in url_clean:
                    ra = parse_retry_after(resp.headers.get("retry-after") if resp.headers else None)
                    ev = {"status": status, "method": resp.request.method, "url": url_clean, "retry_after_sec": ra}
                    self.telemetry.http_events.append(ev)
                    if is_passport:
                        self.telemetry.last_passport_status = status
                        self.telemetry.last_retry_after_sec = ra
                        if "json" in (resp.headers.get("content-type", "").lower()):
                            try:
                                body = resp.json()
                                data = body.get("data") if isinstance(body.get("data"), dict) else {}
                                self.telemetry.last_passport_error_code = data.get("error_code") or body.get("error_code")
                                self.telemetry.last_passport_message = sanitize_text(
                                    data.get("description") or body.get("message") or ""
                                )[:200]
                            except Exception:
                                pass
                    structured_logger.emit(
                        "http_response",
                        level="WARNING" if status >= 400 else "INFO",
                        message=f"HTTP {status} {resp.request.method}",
                        **ev,
                    )
            except Exception:
                pass

        self.page.on("crash", _on_crash)
        self.page.on("console", _on_console)
        self.page.on("requestfailed", _on_req_fail)
        self.page.on("response", _on_resp)

    def navigate(self, url: str, rate_limiter: Optional[SharedRateLimiter] = None) -> None:
        if not self.page:
            raise RuntimeError("Browser has not been started.")

        def _go() -> None:
            t0 = time.time()
            resp = self.page.goto(url, wait_until="domcontentloaded", timeout=self.nav_timeout_ms)
            telemetry.record_navigation_latency(round((time.time() - t0) * 1000, 1))
            self.telemetry.final_url = self.page.url
            if resp and resp.status == 429:
                ra = parse_retry_after(resp.headers.get("retry-after") if resp.headers else None)
                raise RetryableNetworkError(429, f"HTTP 429 navigating to {url}", retry_after_sec=ra)
            if resp and resp.status >= 500:
                raise RetryableNetworkError(resp.status, f"HTTP {resp.status} navigating to {url}")
            self.telemetry.page_loaded = True

        if rate_limiter:
            rate_limiter.execute_transient("navigation", _go)
        else:
            _go()

    def inspect_verification_outcome(self, settle_ms: int = 2000) -> Dict[str, Any]:
        """Classifies verification submission outcome cleanly from DOM + sanitized /passport/ response."""
        if not self.page or self.page.is_closed():
            return {"outcome": "BROWSER_CLOSED", "restricted": True, "reason": "Page closed unexpectedly"}

        self.page.wait_for_timeout(settle_ms)
        dom_text = ""
        try:
            dom_text = self.page.locator("body").inner_text(timeout=3000)
        except Exception:
            pass

        combined_msg = self.telemetry.last_passport_message or dom_text
        outcome = classify_verification_outcome(
            status_code=self.telemetry.last_passport_status,
            message_text=combined_msg,
            error_code=self.telemetry.last_passport_error_code,
        )

        # Explicit DOM check for attempt limit or captcha when /passport/ wasn't JSON
        if detect_attempt_limit_phrase(dom_text):
            outcome = "APP_ATTEMPT_LIMIT"
        elif detect_captcha_phrase(dom_text):
            outcome = "CAPTCHA_REQUIRED"

        restricted = outcome in ("APP_ATTEMPT_LIMIT", "HTTP_429_RATE_LIMIT", "HTTP_403_RESTRICTED")
        return {
            "outcome": outcome,
            "restricted": restricted,
            "status_code": self.telemetry.last_passport_status,
            "error_code": self.telemetry.last_passport_error_code,
            "retry_after_sec": self.telemetry.last_retry_after_sec,
            "message": sanitize_text(self.telemetry.last_passport_message or (dom_text[:180] if restricted else "")),
        }

    def close(self) -> None:
        for obj in (self._context, self._browser):
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass
        self._context = None
        self._browser = None
        self.page = None
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None

    async def run_observed_session(
        self,
        url: str,
        observer: Any,
        stop_event: Any,
        har_output_path: Optional[str] = None,
    ) -> None:
        """Runs an isolated async Playwright session for manual observation and clean teardown."""
        import asyncio
        from pathlib import Path
        import tempfile
        from playwright.async_api import async_playwright

        launch_args = ["--no-default-browser-check", "--no-first-run"]
        launch_kwargs: Dict[str, Any] = {
            "headless": self.headless,
            "args": launch_args,
            "timeout": self.startup_timeout_ms,
        }
        pw_proxy = self._playwright_proxy()
        if pw_proxy:
            launch_kwargs["proxy"] = pw_proxy

        raw_har_path: Optional[Path] = None
        ctx_kwargs: Dict[str, Any] = {"locale": self.locale, "viewport": {"width": 1280, "height": 900}}
        if self.timezone_id:
            ctx_kwargs["timezone_id"] = self.timezone_id
        if har_output_path:
            fd, tmp_name = tempfile.mkstemp(prefix="_raw_har_", suffix=".har")
            os.close(fd)
            raw_har_path = Path(tmp_name)
            ctx_kwargs["record_har_path"] = str(raw_har_path)
            ctx_kwargs["record_har_mode"] = "full"

        browser = None
        context = None
        try:
            async with async_playwright() as pw:
                if self.engine == "chrome":
                    try:
                        browser = await pw.chromium.launch(**{**launch_kwargs, "channel": "chrome"})
                    except Exception:
                        exe = next((p for p in CHROME_PATHS if os.path.isfile(p)), None)
                        browser = await pw.chromium.launch(**({**launch_kwargs, "executable_path": exe} if exe else launch_kwargs))
                else:
                    browser = await pw.chromium.launch(**launch_kwargs)

                context = await browser.new_context(**ctx_kwargs)
                page = await context.new_page()
                ver = str(browser.version)
                try:
                    actual_tz = str(await page.evaluate("() => Intl.DateTimeFormat().resolvedOptions().timeZone"))
                except Exception:
                    actual_tz = self.timezone_id or "unknown"

                self.telemetry.browser_version = ver
                self.telemetry.actual_timezone = actual_tz
                telemetry.record_browser_init(True, self.engine, ver)
                observer.attach(browser=browser, page=page, engine=self.engine, version=ver, actual_timezone=actual_tz)

                try:
                    t0 = time.time()
                    await page.goto(url, wait_until="domcontentloaded", timeout=self.nav_timeout_ms)
                    telemetry.record_navigation_latency(round((time.time() - t0) * 1000, 1))
                except Exception as nav_err:
                    observer._add_timeline("navigation_error", "NETWORK_ERROR", sanitize_text(str(nav_err)))

                while not stop_event.is_set() and not page.is_closed():
                    await observer.poll_dom_state_async(page)
                    await asyncio.sleep(0.35)

                if context is not None:
                    try:
                        await asyncio.wait_for(context.close(), timeout=2.0)
                    except Exception:
                        pass
                if browser is not None:
                    try:
                        await asyncio.wait_for(browser.close(), timeout=2.0)
                    except Exception:
                        pass
        except Exception as exc:
            telemetry.record_browser_init(False, self.engine)
            observer._add_timeline("browser_session_error", "BROWSER_ERROR", sanitize_text(str(exc)))
        finally:
            if raw_har_path is not None and har_output_path:
                sanitize_har_file(raw_har_path, Path(har_output_path))
            observer.mark_disconnected()
