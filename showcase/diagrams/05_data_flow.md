# Unified Data Flow & Sanitization Pipeline

```mermaid
flowchart LR
    subgraph RawSources["Subsystem Storage & Telemetry"]
        YT_CSV[("yt_watch_engine/results/\nsession_summary.json + view_sessions_log.csv")]
        IG_JSON[("ig_ops_suite/data/\ncreated_accounts.json + instagram_state.json")]
        TT_JSON[("tiktok_phone_webshare/ & poc_script_tiktok/\naccount JSON records + telemetry")]
        ENV[(".env Secrets & Proxy Config\nPROXY_*, DEFAULT_*, TARGET_*")]
    end

    subgraph Sanitization["Redaction & Masking Gate (proxy_bridge.py)"]
        R_PRX["redact_proxy_url()\nMask user:pass in URLs"]
        R_CNT["mask_contact()\nMask email & phone PII"]
        R_REC["sanitize_account_record()\nStrip password, email_password, otp, cookies"]
    end

    subgraph Sinks["Unified API & Operator UI"]
        API_OV["GET /api/overview"]
        API_AC["GET /api/accounts"]
        SSE_EV["GET /api/events (SSE)"]
        UI_TBL["Single-Page Dashboard Tabs & Registry Table"]
    end

    YT_CSV --> R_PRX --> API_AC
    IG_JSON --> R_REC --> API_AC
    TT_JSON --> R_REC --> API_AC
    ENV --> R_PRX --> API_OV
    API_OV & API_AC & SSE_EV --> UI_TBL
```
