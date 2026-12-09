# Error Classification & Recovery Flow (`tiktok_shared` & `instagram_suite`)

```mermaid
flowchart TD
    EVT(["Network, Proxy, HTTP, or Browser Failure"]) --> CLS["classify_failure() / classify_proxy_error()"]
    CLS --> BUCKET{"Failure Source"}

    BUCKET -->|"AUTH_FAILED / PROXY_AUTH_FAILURE (407)"| HALT1["NO_RETRY + hard_stop=True\nAlert: Verify DataImpulse quota/creds"]
    BUCKET -->|"HTTP_RATE_LIMIT (429) / PLATFORM_ATTEMPT_LIMIT"| HALT2["COOLDOWN_ONLY + hard_stop=True\nTrigger Persistent Cooldown + Open Circuit Breaker"]
    BUCKET -->|"PLATFORM_APPLICATION_ERROR (e.g. error_code 7)"| HALT3["NO_RETRY + hard_stop=True\nPreserve Sanitized Correlation Headers"]
    BUCKET -->|"CAPTCHA_REQUIRED"| HALT4["USER_ACTION_REQUIRED + hard_stop=True\nPause Automation & Hand Off to Manual Window"]
    BUCKET -->|"DNS / Timeout / BROWSER_INITIALIZATION"| RET["SAFE_INFRA_RETRY\nExponential Backoff within RateLimiter Bounds"]
    BUCKET -->|"AUXILIARY_FAILURE (mon16/telemetry/CORS)"| ISO["Log as AUXILIARY (hard_stop=False)\nPrevent Misattribution to Signup Flow"]
```
