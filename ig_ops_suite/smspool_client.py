#!/usr/bin/env python3
"""SMSPool API Client for Instagram Verification & Phone Provisioning.

Comprehensive integration of SMSPool (https://api.smspool.net) REST API v1.0.
Documentation:
- Server: https://api.smspool.net
- Authentication: Bearer token (Authorization: Bearer <key>)
- Endpoints:
  * Health check: GET /up
  * Wallet balance: POST /request/balance
  * Auto country scoring: POST /request/auto_country
  * Success rate per country: POST /request/success_rate
  * Suggested countries: POST /request/suggested_countries
  * Valid & active pools: POST /pool/retrieve_valid, POST /pool/retrieve_all
  * Catalog lists: GET /country/retrieve_all, GET /service/retrieve_all
  * SMS stock: POST /sms/stock, POST /sms/all_stock
  * SMS order placement: POST /purchase/sms (with Idempotency-Key & v2 response)
  * SMS status check: POST /sms/check
  * Active orders retrieval: POST /request/active (rate-limit safe polling)
  * Cancellation & refund: POST /sms/cancel, POST /sms/cancel_all
  * Resend request: POST /sms/resend
  * Order history: POST /request/history
  * Carrier lookup: POST /carrier/paid_lookup
  * Webhook signature validation: HMAC-SHA256 (X-SMSPool-Signature)
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional
import urllib.error
import urllib.parse
import urllib.request
import uuid

logger = logging.getLogger("smspool_client")

API_BASE_URL = "https://api.smspool.net"
DEFAULT_SERVICE_ID = "457"  # 'Instagram / Threads' in SMSPool catalog
DEFAULT_COUNTRY = "US"      # United States (ISO / Country ID 1)
OTP_REGEX = re.compile(r"(?<!\d)(\d{6})(?!\d)")


class SMSPoolError(Exception):
    """Custom exception for SMSPool API errors."""

    def __init__(self, message: str, error_type: Optional[str] = None, status_code: Optional[int] = None):
        super().__init__(message)
        self.message = message
        self.error_type = error_type
        self.status_code = status_code


class SMSPoolClient:
    """Production client for SMSPool (smspool.net) REST API v1.0."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = (api_key or os.getenv("SMSPOOL_API_KEY", "")).strip()

    def _make_request(
        self,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        method: str = "POST",
        headers_extra: Optional[Dict[str, str]] = None,
        timeout: int = 25,
    ) -> Dict[str, Any]:
        """Make an authenticated HTTP request to SMSPool API."""
        url = f"{API_BASE_URL.rstrip('/')}/{endpoint.lstrip('/')}"
        payload = dict(data or {})

        headers = {
            "User-Agent": "Kestrel Ops-Instagram-Suite/2.0",
            "Accept": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        if headers_extra:
            headers.update(headers_extra)

        encoded_data = None
        if method.upper() == "POST":
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            # Keep key in payload as secondary fallback if Bearer header is filtered by proxies
            if self.api_key and "key" not in payload:
                payload["key"] = self.api_key
            encoded_data = urllib.parse.urlencode(payload).encode("utf-8")
        elif payload:
            query = urllib.parse.urlencode(payload)
            url = f"{url}?{query}"

        req = urllib.request.Request(url, data=encoded_data, headers=headers, method=method.upper())

        from core.rate_limiter import (
            AccessSuspendedError,
            CircuitBreakerOpenError,
            RateLimitQuotaExceededError,
            RetryableHTTPError,
            parse_retry_after,
            rate_limiter,
        )

        # Cache read-only metadata catalog endpoints briefly to avoid redundant requests
        cache_key = None
        if method.upper() == "GET" and endpoint in ("up", "country/retrieve_all", "service/retrieve_all"):
            cache_key = f"smspool:{endpoint}"

        def _do_http() -> Dict[str, Any]:
            # Bypass env *_PROXY (such as DEFAULT_PROXY -> ProxyHandler.default_open) so API calls go direct
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with opener.open(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    try:
                        return json.loads(raw)
                    except json.JSONDecodeError:
                        return {"success": 0, "message": raw}
            except urllib.error.HTTPError as he:
                try:
                    err_body = he.read().decode("utf-8", errors="replace")
                    ra_hdr = he.headers.get("Retry-After") if he.headers else None
                    code = he.code
                finally:
                    he.close()
                logger.error("SMSPool HTTP error %s (%s): %s", code, url, err_body)
                if code == 403:
                    raise AccessSuspendedError(f"SMSPool HTTP 403 on {endpoint}: {err_body}")
                if code in (429, 503) or (500 <= code < 600):
                    raise RetryableHTTPError(
                        status_code=code,
                        message=f"HTTP {code}: {err_body}",
                        retry_after_sec=parse_retry_after(ra_hdr),
                    )
                try:
                    parsed = json.loads(err_body)
                    if isinstance(parsed, dict):
                        parsed["http_status"] = code
                    return parsed
                except Exception:
                    return {"success": 0, "http_status": code, "message": f"HTTP {code}: {err_body}"}

        try:
            return rate_limiter.execute_sync(
                endpoint=f"smspool:{endpoint}",
                fn=_do_http,
                cache_key=cache_key,
            )
        except (AccessSuspendedError, CircuitBreakerOpenError, RateLimitQuotaExceededError) as rl_err:
            logger.warning("SMSPool request halted by rate-limit guard (%s): %s", endpoint, rl_err)
            return {"success": 0, "rate_limited": True, "message": str(rl_err)}
        except RetryableHTTPError as r_err:
            return {"success": 0, "http_status": r_err.status_code, "message": str(r_err)}
        except Exception as e:
            logger.error("SMSPool connection error: %s", e)
            return {"success": 0, "message": str(e)}

    # =========================================================================
    # SYSTEM HEALTH & STATUS
    # =========================================================================

    def health_check(self) -> Dict[str, Any]:
        """Checks SMSPool service health via GET /up. Needs no API key.
        
        Returns:
            Dict containing status ('ok' or 'degraded'), db (bool), cache (bool).
        """
        res = self._make_request("up", method="GET")
        is_ok = bool(res.get("status") == "ok")
        return {
            "success": is_ok,
            "status": res.get("status", "unknown"),
            "db": res.get("db", False),
            "cache": res.get("cache", False),
            "raw": res,
        }

    # =========================================================================
    # INFORMATION & WALLET ENDPOINTS
    # =========================================================================

    def check_balance(self) -> Dict[str, Any]:
        """Retrieves your account balance in USD via POST /request/balance."""
        if not self.api_key:
            return {"success": False, "balance": 0.0, "message": "SMSPool API Key is not configured."}

        res = self._make_request("request/balance", method="POST")
        if "balance" in res:
            try:
                bal = float(res["balance"])
                return {"success": True, "balance": bal, "currency": "USD", "formatted": f"${bal:.2f}"}
            except (ValueError, TypeError):
                return {"success": True, "balance": res["balance"], "currency": "USD", "formatted": str(res["balance"])}

        msg = res.get("message") or res.get("error") or "Unknown error retrieving balance."
        return {"success": False, "balance": 0.0, "message": msg}

    def get_auto_country(
        self,
        service: str = DEFAULT_SERVICE_ID,
        pricing_option: int = 1,
    ) -> Dict[str, Any]:
        """Picks the best country for a service scored on expected success rate & stock.
        
        POST /request/auto_country
        pricing_option=1 prefers cheapest country within reach of the best score.
        pricing_option=0 picks purely on score.
        """
        payload = {
            "service": service,
            "pricing_option": pricing_option,
        }
        res = self._make_request("request/auto_country", data=payload, method="POST")
        return res

    def get_success_rates(
        self,
        service: str = DEFAULT_SERVICE_ID,
        country: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve country success rates per service via POST /request/success_rate."""
        payload: Dict[str, Any] = {"service": service}
        if country:
            payload["country"] = country
        res = self._make_request("request/success_rate", data=payload, method="POST")
        if isinstance(res, list):
            return res
        return []

    def get_suggested_countries(self, service: str = DEFAULT_SERVICE_ID) -> List[Dict[str, Any]]:
        """Retrieve suggested countries for a service via POST /request/suggested_countries."""
        payload = {"service": service}
        res = self._make_request("request/suggested_countries", data=payload, method="POST")
        if isinstance(res, list):
            return res
        return []

    def get_valid_pools(
        self,
        country: str = DEFAULT_COUNTRY,
        service: str = DEFAULT_SERVICE_ID,
        include_stock: str = "",
        web: str = "1",
    ) -> List[Dict[str, Any]]:
        """Retrieve valid pools for a country and service via POST /pool/retrieve_valid."""
        payload = {
            "country": country,
            "service": service,
            "include_stock": include_stock,
            "web": web,
        }
        res = self._make_request("pool/retrieve_valid", data=payload, method="POST")
        if isinstance(res, list):
            return res
        return []

    def get_all_pools(self) -> List[Dict[str, Any]]:
        """Retrieve active pool list via POST /pool/retrieve_all."""
        res = self._make_request("pool/retrieve_all", method="POST")
        if isinstance(res, list):
            return res
        return []

    def retrieve_countries(self, show_all: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch full country list via GET /country/retrieve_all."""
        data = {"show_all": show_all} if show_all else None
        res = self._make_request("country/retrieve_all", data=data, method="GET")
        if isinstance(res, list):
            return res
        return []

    def retrieve_services(self, country: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch supported service list via GET /service/retrieve_all."""
        data = {"country": country} if country else None
        res = self._make_request("service/retrieve_all", data=data, method="GET")
        if isinstance(res, list):
            return res
        return []

    def find_service_id(self, service_name: str = "Instagram") -> Optional[str]:
        """Finds service ID by fuzzy name match in SMSPool catalog."""
        services = self.retrieve_services()
        query = service_name.lower().strip()
        for s in services:
            s_name = str(s.get("name", "")).lower()
            if query in s_name or s_name in query:
                return str(s.get("ID"))
        return None

    def get_stock(
        self,
        service: str = DEFAULT_SERVICE_ID,
        country: str = DEFAULT_COUNTRY,
        pool: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Check one-time SMS stock via POST /sms/stock."""
        payload: Dict[str, Any] = {"service": service, "country": country}
        if pool:
            payload["pool"] = pool
        return self._make_request("sms/stock", data=payload, method="POST")

    def get_all_stock(self) -> Dict[str, Any]:
        """Check one-time stock across all services via POST /sms/all_stock."""
        return self._make_request("sms/all_stock", method="POST")

    # =========================================================================
    # SMS PURCHASE & ORDER MANAGEMENT
    # =========================================================================

    def purchase_sms(
        self,
        service: str = DEFAULT_SERVICE_ID,
        country: str = DEFAULT_COUNTRY,
        auto_country: bool = False,
        pricing_option: int = 1,
        max_price: Optional[float] = None,
        pool: Optional[str] = None,
        quantity: int = 1,
        areacode: Optional[str] = None,
        exclude: int = 0,
        activation_type: str = "SMS",
        carrier: Optional[int] = None,
        phonenumber: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Orders one or more numbers for a service via POST /purchase/sms.
        
        Args:
            service: Service name or ID (default "457" for Instagram).
            country: Country ISO or ID (e.g. "US" or 1). Ignored if auto_country=True.
            auto_country: If True, SMSPool automatically selects the highest success rate country.
            pricing_option: 0 for cheapest, 1 for highest success rate.
            max_price: Maximum price willing to pay per number in USD.
            pool: Pool ID or pool name from get_all_pools().
            quantity: Number of lines to order.
            areacode: Area codes in JSON format (e.g. "[212, 310]").
            exclude: 1 to exclude listed area codes, 0 to include.
            activation_type: "SMS", "VOICE", or "FLASH" (default "SMS").
            carrier: 1 or 2 for Foxtrot US carrier selection.
            phonenumber: Specific phone number if re-ordering.
            idempotency_key: Unique purchase identifier to prevent duplicate buys.

        Returns:
            Dict containing order_id, phonenumber, cc, full_number, country, cost, expires_in, etc.
        """
        if not self.api_key:
            return {"success": False, "message": "SMSPool API Key is required."}

        data: Dict[str, Any] = {
            "service": service,
            "activation_type": activation_type,
            "pricing_option": pricing_option,
            "quantity": quantity,
            "response": "v2",
        }

        if auto_country:
            data["auto_country"] = 1
        else:
            data["country"] = country

        if pool:
            data["pool"] = pool
        if max_price is not None:
            data["max_price"] = max_price
        if areacode:
            data["areacode"] = areacode
            if exclude:
                data["exclude"] = exclude
        if carrier:
            data["carrier"] = carrier
        if phonenumber:
            data["phonenumber"] = phonenumber

        headers = {
            "Idempotency-Key": idempotency_key or str(uuid.uuid4()),
        }

        res = self._make_request("purchase/sms", data=data, method="POST", headers_extra=headers)

        # Handle v2 response structure
        # v2 structure: { success: 1, orders: [...], failed: [], message: "...", auto_country: {...} }
        if "orders" in res and isinstance(res["orders"], list) and len(res["orders"]) > 0:
            first_order = res["orders"][0]
            order_id = str(first_order.get("order_id") or first_order.get("order_code") or "")
            cc = str(first_order.get("cc", "")).lstrip("+")
            raw_phone = str(first_order.get("phonenumber") or first_order.get("number") or "")

            if raw_phone.startswith("+"):
                full_phone = raw_phone
            elif cc and not raw_phone.startswith(cc):
                full_phone = f"+{cc}{raw_phone}"
            else:
                full_phone = f"+{raw_phone}"

            return {
                "success": True,
                "order_id": order_id,
                "cc": cc,
                "phonenumber": raw_phone,
                "full_number": full_phone,
                "country": first_order.get("country", res.get("auto_country", {}).get("name", country)),
                "service": first_order.get("service", service),
                "pool": first_order.get("pool"),
                "cost": first_order.get("cost", "0.00"),
                "expires_in": first_order.get("expires_in", 1200),
                "expiration": first_order.get("expiration"),
                "message": res.get("message", "Number acquired successfully."),
                "auto_country": res.get("auto_country"),
                "raw": res,
            }

        # Handle v1 response fallback: { success: 1, number: ..., cc: "1", phonenumber: ..., order_id: ... }
        success_val = res.get("success")
        if success_val == 1 or str(success_val) == "1":
            order_id = str(res.get("order_id", ""))
            cc = str(res.get("cc", "")).lstrip("+")
            raw_phone = str(res.get("phonenumber") or res.get("number") or "")

            # Construct clean E.164 international format (+1234567890)
            if raw_phone.startswith("+"):
                full_phone = raw_phone
            elif cc and not raw_phone.startswith(cc):
                full_phone = f"+{cc}{raw_phone}"
            else:
                full_phone = f"+{raw_phone}"

            return {
                "success": True,
                "order_id": order_id,
                "cc": cc,
                "phonenumber": raw_phone,
                "full_number": full_phone,
                "country": res.get("country", country),
                "service": res.get("service", service),
                "pool": res.get("pool"),
                "cost": res.get("cost", "0.00"),
                "expires_in": res.get("expires_in", 1200),
                "expiration": res.get("expiration"),
                "message": res.get("message", "Number acquired successfully."),
                "auto_country": res.get("auto_country"),
                "raw": res,
            }

        err_type = res.get("type", "UNKNOWN_ERROR")
        msg = res.get("message") or res.get("error") or f"Purchase failed ({err_type})."
        return {"success": False, "type": err_type, "message": msg, "raw": res}

    def check_sms(self, order_id: str) -> Dict[str, Any]:
        """Check status of an active SMS order via POST /sms/check.
        
        Status codes:
            1: Pending (waiting for incoming SMS code)
            2: Expired
            3: Completed (SMS received)
            5: Cancelled
            6: Refunded
        """
        if not self.api_key:
            return {"success": False, "message": "SMSPool API Key is required."}

        res = self._make_request("sms/check", data={"orderid": order_id}, method="POST")

        status = res.get("status")
        sms_code = res.get("sms")
        full_sms = res.get("full_sms", "")

        # Fallback: extract 6-digit OTP from full_sms if 'sms' field is empty
        if not sms_code and full_sms:
            match = OTP_REGEX.search(full_sms)
            if match:
                sms_code = match.group(1)

        return {
            "success": True if status == 3 else False,
            "status": status,
            "status_text": self._status_to_text(status),
            "sms": str(sms_code).strip() if sms_code else "",
            "full_sms": full_sms,
            "time_left": res.get("time_left", 0),
            "expiration": res.get("expiration"),
            "raw": res,
        }

    def get_active_orders(self) -> List[Dict[str, Any]]:
        """Retrieves all current active orders via POST /request/active.
        
        Recommended by SMSPool documentation over /sms/check to prevent rate limits.
        """
        if not self.api_key:
            return []
        res = self._make_request("request/active", method="POST")
        if isinstance(res, list):
            return res
        return []

    def check_order_in_active_orders(self, order_id: str) -> Optional[Dict[str, Any]]:
        """Checks if a specific order_id has completed code in active orders list."""
        orders = self.get_active_orders()
        for o in orders:
            o_code = str(o.get("order_code") or o.get("orderid") or "")
            if o_code == order_id:
                code = o.get("code")
                full_code = o.get("full_code") or ""
                # Parse code if completed
                if code and code != "0" and code != 0:
                    return {
                        "status": 3,
                        "sms": str(code).strip(),
                        "full_sms": full_code,
                        "time_left": o.get("time_left", 0),
                    }
                return {
                    "status": 1,
                    "sms": "",
                    "full_sms": full_code,
                    "time_left": o.get("time_left", 0),
                }
        return None

    def cancel_sms(self, order_id: str) -> Dict[str, Any]:
        """Cancels an active SMS order to trigger a full refund via POST /sms/cancel."""
        if not self.api_key:
            return {"success": False, "message": "SMSPool API Key is required."}

        res = self._make_request("sms/cancel", data={"orderid": order_id}, method="POST")
        success_val = res.get("success")
        is_success = bool(success_val == 1 or str(success_val) == "1")
        msg = res.get("message", "Order cancelled and refunded." if is_success else "Could not cancel order.")
        return {"success": is_success, "message": msg, "raw": res}

    def cancel_all_sms(self) -> Dict[str, Any]:
        """Cancels all active SMS orders via POST /sms/cancel_all."""
        if not self.api_key:
            return {"success": False, "message": "SMSPool API Key is required."}
        return self._make_request("sms/cancel_all", method="POST")

    def resend_sms(self, order_id: str) -> Dict[str, Any]:
        """Requests SMSPool to resend / re-listen via POST /sms/resend."""
        if not self.api_key:
            return {"success": False, "message": "SMSPool API Key is required."}
        return self._make_request("sms/resend", data={"orderid": order_id}, method="POST")

    def get_order_history(self) -> List[Dict[str, Any]]:
        """Retrieves order history via POST /request/history."""
        if not self.api_key:
            return []
        res = self._make_request("request/history", method="POST")
        if isinstance(res, list):
            return res
        return []

    # =========================================================================
    # CARRIER LOOKUP
    # =========================================================================

    def carrier_lookup(self, phonenumber: str) -> Dict[str, Any]:
        """Performs a paid phone number carrier lookup via POST /carrier/paid_lookup.
        
        Costs $0.01 per successful lookup.
        """
        if not self.api_key:
            return {"success": False, "message": "SMSPool API Key is required."}
        clean_number = "".join(c for c in phonenumber if c.isdigit())
        return self._make_request("carrier/paid_lookup", data={"phonenumber": clean_number}, method="POST")

    # =========================================================================
    # WEBHOOK UTILITIES
    # =========================================================================

    @staticmethod
    def verify_webhook_signature(raw_body: bytes, signature_header: str, secret: str) -> bool:
        """Verifies an incoming webhook signature against your signing secret.
        
        Header format: t=<unix time>,v1=<hex HMAC-SHA256 of "<t>.<raw body>">
        """
        try:
            parts = dict(item.split("=", 1) for item in signature_header.split(","))
            t = parts.get("t")
            v1 = parts.get("v1")
            if not t or not v1:
                return False

            expected_payload = f"{t}.".encode("utf-8") + raw_body
            computed_v1 = hmac.new(secret.encode("utf-8"), expected_payload, hashlib.sha256).hexdigest()
            return hmac.compare_digest(computed_v1, v1)
        except Exception:
            return False

    # =========================================================================
    # ASYNC & SYNC POLLING UTILITIES
    # =========================================================================

    async def wait_for_sms_otp_async(
        self,
        order_id: str,
        timeout_seconds: int = 180,
        poll_interval: float = 3.5,
        status_logger: Optional[Callable[[str], None]] = None,
    ) -> Optional[str]:
        """Asynchronously polls SMSPool until the OTP arrives or timeout expires.
        
        Combines /request/active (to prevent rate limits) with /sms/check.
        Automatically cancels & refunds the order if it times out without receiving an SMS.
        """
        deadline = time.time() + timeout_seconds
        start_time = time.time()
        iteration = 0

        while time.time() < deadline:
            iteration += 1
            elapsed = int(time.time() - start_time)
            remaining = int(deadline - time.time())

            # 1. Try checking active orders first (best practice per docs)
            active_info = self.check_order_in_active_orders(order_id)
            if active_info and active_info.get("status") == 3 and active_info.get("sms"):
                sms = active_info["sms"]
                if status_logger:
                    status_logger(f"SMS Verification Code Received via active orders: {sms}")
                return str(sms).strip()

            # 2. Check /sms/check directly every few cycles
            res = self.check_sms(order_id)
            status = res.get("status")
            sms = res.get("sms")

            if status_logger:
                status_logger(
                    f"Polling SMSPool [Order {order_id}]: {res.get('status_text')} "
                    f"(Elapsed: {elapsed}s, Remaining: {remaining}s)"
                )

            # Completed: OTP code arrived!
            if status == 3 and sms:
                if status_logger:
                    status_logger(f"SMS Verification Code Received: {sms}")
                return str(sms).strip()

            # Terminal unfulfilled states: Expired, Cancelled, Refunded
            if status in (2, 5, 6):
                if status_logger:
                    status_logger(f"SMSPool Order {order_id} ended with terminal status: {res.get('status_text')}")
                return None

            await asyncio.sleep(poll_interval)

        # Timeout reached: cancel order to release balance
        if status_logger:
            status_logger(f"Timed out after {timeout_seconds}s waiting for SMS. Triggering cancellation & refund...")
        try:
            cancel_res = self.cancel_sms(order_id)
            if status_logger:
                status_logger(f"SMSPool Refund Status: {cancel_res.get('message')}")
        except Exception as e:
            logger.warning("Could not auto-cancel timed out SMS order %s: %s", order_id, e)

        return None

    def wait_for_sms_otp(
        self,
        order_id: str,
        timeout_seconds: int = 180,
        poll_interval: float = 3.5,
        callback: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ) -> Optional[str]:
        """Synchronous polling wrapper for non-async environments."""
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            res = self.check_sms(order_id)
            status = res.get("status")
            sms = res.get("sms")

            if callback:
                try:
                    callback(res.get("status_text", "Pending"), res)
                except Exception:
                    pass

            if status == 3 and sms:
                return str(sms).strip()
            if status in (2, 5, 6):
                return None
            time.sleep(poll_interval)

        try:
            self.cancel_sms(order_id)
        except Exception:
            pass
        return None

    @staticmethod
    def _status_to_text(status: Optional[int]) -> str:
        status_map = {
            1: "Pending (Waiting for SMS)",
            2: "Expired",
            3: "Completed (Code Received)",
            4: "Resend Requested",
            5: "Cancelled",
            6: "Refunded",
            7: "Processing",
            8: "Activating",
        }
        return status_map.get(status, f"Status ({status})")
