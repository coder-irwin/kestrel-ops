# Error Classification, Safety Gate & Circuit Breaker Flow

```mermaid
flowchart TD
    INP(["Proxy Probe, Browser Nav, or Platform HTTP Response"]) --> CLASS["tiktok_shared/error_classifier.py\nOR core/network.py"]
    CLASS --> TYPE{"Failure Classification"}

    TYPE -->|"PROXY_AUTH_FAILURE (407)"| HALT1["NO_RETRY + hard_stop=True\nPrompt operator: check DataImpulse quota/creds"]
    TYPE -->|"PLATFORM_ATTEMPT_LIMIT / HTTP 403 / 429"| HALT2["Trip CircuitBreaker OPEN\nPersist Cooldown + Stop"]
    TYPE -->|"PLATFORM_APPLICATION_ERROR (error_code 7)"| HALT3["NO_RETRY + hard_stop=True\nLog sanitized correlation headers"]
    TYPE -->|"CAPTCHA_REQUIRED"| HALT4["USER_ACTION_REQUIRED + hard_stop=True\nPause & leave visible window to user"]
    TYPE -->|"DNS_FAILURE / Timeout"| RETRY["SAFE_INFRA_RETRY\nBounded exponential backoff"]
    TYPE -->|"AUXILIARY_FAILURE"| IGN["Isolate noise telemetry\nKeep main state uncorrupted"]
```
